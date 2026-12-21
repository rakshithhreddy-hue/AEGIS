"""Phase 15: Hybrid Two-Stage Detection & Localisation experiment on VisA PCB1.

Stage 1 (image-level gating):
  Proven Phase 13 full-image detector (mobilenet_v3_small_v1 + patchcore_lite,
  512px, grid_size=32, max_memory_patches=4096, recall_at_min, smooth sigma=8.0).

Stage 2 (conditional spatial localisation):
  Overlap-aware tiling (tile_size=512, overlap=0.25, 256px/g16, bank=4096) invoked
  ONLY for images flagged as anomalous by Stage 1. Never modifies Stage 1 image
  decisions or metrics.

Runs validation-only by default. Pass `--include-test` only once after freezing
the configuration on validation.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil

from aegis.core.config import get_settings
from aegis.core.paths import ensure_within_root
from aegis.engines.anomaly import create_detector
from aegis.engines.datasets import build_dataset_manifest
from aegis.engines.evaluation import (
    evaluate_pixel_metrics,
    evaluate_predictions,
    select_pixel_validation_threshold,
    select_validation_threshold,
)
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.preprocessing import (
    inverse_map_score_map,
    preprocess_image,
    stitch_tile_scores,
    tile_image,
)


def run_hybrid_experiment(
    dataset_dir: Path,
    include_test: bool = False,
    tile_size: int = 512,
    overlap: float = 0.25,
    pixel_smooth_sigma: float = 8.0,
    pixel_candidates: int = 32,
    output_path: Path | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    ds_dir = dataset_dir.resolve()
    manifest = build_dataset_manifest(
        ds_dir, name=ds_dir.name, version="cli", license_name="CC-BY-4.0", aegis_root=settings.root
    )
    train_items = [it for it in manifest.items if it.split == "train" and it.label == "normal"]
    val_items = [it for it in manifest.items if it.split == "val"]
    test_items = [it for it in manifest.items if it.split == "test"] if include_test else []
    if not train_items or not val_items:
        raise ValueError("Dataset requires train/normal and val images.")

    # Stage 1 fit: full-image 512px/g32/bank=4096
    ext_s1 = get_feature_extractor("mobilenet_v3_small_v1", grid_size=32)
    det_s1 = create_detector("patchcore_lite", {"max_memory_patches": 4096})
    t0 = time.perf_counter()
    s1_feats = []
    for it in train_items:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        lb, _ = preprocess_image(rgb, target_size=512)
        s1_feats.append(ext_s1.extract(lb))
    s1_fit = det_s1.fit(s1_feats)
    s1_fit_s = round(time.perf_counter() - t0, 2)
    del s1_feats

    # Stage 2 fit: overlap tiles from subsampled train/normal (RAM-bounded)
    ext_s2 = get_feature_extractor("mobilenet_v3_small_v1", grid_size=16)
    det_s2 = create_detector("patchcore_lite", {"max_memory_patches": 4096})
    t0 = time.perf_counter()
    s2_feats = []
    for it in train_items[::2]:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        tiles, _ = tile_image(rgb, tile_size=tile_size, overlap=overlap)
        for tile in tiles[::2]:
            lb, _ = preprocess_image(tile, target_size=256)
            s2_feats.append(ext_s2.extract(lb))
    s2_fit = det_s2.fit(s2_feats)
    s2_fit_s = round(time.perf_counter() - t0, 2)
    del s2_feats

    def _run_split(
        items,
        split_name: str,
        img_thr: float | None,
        px_thr_override: float | None,
        allow_tune: bool,
    ) -> tuple[dict[str, Any], float, float]:
        labels: list[int] = []
        s1_scores: list[float] = []
        s1_latencies: list[float] = []
        s2_latencies: list[float] = []
        s2_invoked_count = 0
        # Store per-sample caches for threshold calibration & pixel evaluation
        gt_masks: list[np.ndarray] = []
        s1_maps: list[np.ndarray] = []
        s2_maps: list[np.ndarray | None] = []
        sample_scores: list[float] = []

        for it in items:
            img_path = ds_dir / it.rel_path
            raw = img_path.read_bytes()
            _, rgb = decode_and_validate_image(raw, img_path.name, settings)
            h, w = rgb.shape[:2]

            t_s1 = time.perf_counter()
            lb, meta = preprocess_image(rgb, target_size=512)
            feats = ext_s1.extract(lb)
            pred = det_s1.predict(feats)
            s1_ms = (time.perf_counter() - t_s1) * 1000.0
            s1_latencies.append(s1_ms)
            score = float(pred.image_score)
            labels.append(1 if it.label == "anomaly" else 0)
            s1_scores.append(score)

            gt_path = ds_dir / "ground_truth" / split_name / f"{img_path.stem}.png"
            if gt_path.is_file():
                gt = cv2.imread(str(gt_path), cv2.IMREAD_GRAYSCALE)
                if gt is not None:
                    full_s1 = inverse_map_score_map(pred.patch_score_map, meta)
                    if pixel_smooth_sigma > 0.0:
                        full_s1 = cv2.GaussianBlur(
                            full_s1.astype(np.float32),
                            (0, 0),
                            sigmaX=float(pixel_smooth_sigma),
                            sigmaY=float(pixel_smooth_sigma),
                        )
                    if gt.shape != full_s1.shape:
                        gt = cv2.resize(gt, (w, h), interpolation=cv2.INTER_NEAREST)
                    gt_masks.append((gt > 0).astype(np.uint8))
                    s1_maps.append(full_s1)
                    sample_scores.append(score)
                    s2_maps.append(None)

        # Stage 1 image threshold: calibrate strictly on val, reuse on test.
        cal_img: dict[str, Any] = {}
        eff_img_thr = float(det_s1.threshold) if img_thr is None else float(img_thr)
        if allow_tune and len(set(labels)) == 2:
            cal_img = select_validation_threshold(labels, s1_scores, method="recall_at_min")
            eff_img_thr = float(cal_img["threshold"])

        ev = evaluate_predictions(labels, s1_scores, threshold=eff_img_thr, latencies_ms=s1_latencies)

        # Stage 2 conditional tiling: run ONLY on images flagged anomalous by Stage 1.
        # Compute Stage 2 maps only for samples with GT masks that Stage 1 flagged.
        mask_idx = 0
        for it, score in zip(items, s1_scores, strict=True):
            flagged = score >= eff_img_thr
            if not flagged:
                s2_latencies.append(0.0)
                if (ds_dir / "ground_truth" / split_name / f"{Path(it.rel_path).stem}.png").is_file():
                    mask_idx += 1
                continue
            s2_invoked_count += 1
            img_path = ds_dir / it.rel_path
            raw = img_path.read_bytes()
            _, rgb = decode_and_validate_image(raw, img_path.name, settings)
            h, w = rgb.shape[:2]
            t_s2 = time.perf_counter()
            tiles, specs = tile_image(rgb, tile_size=tile_size, overlap=overlap)
            tile_smaps = []
            for tile in tiles:
                lb_t, _ = preprocess_image(tile, target_size=256)
                f_t = ext_s2.extract(lb_t)
                p_t = det_s2.predict(f_t)
                tile_smaps.append(p_t.patch_score_map)
            stitched = stitch_tile_scores(tile_smaps, specs, orig_height=h, orig_width=w)
            s2_latencies.append((time.perf_counter() - t_s2) * 1000.0)

            gt_path = ds_dir / "ground_truth" / split_name / f"{img_path.stem}.png"
            if gt_path.is_file() and mask_idx < len(s2_maps):
                s2_maps[mask_idx] = stitched
                mask_idx += 1

        # Hybrid map: use Stage 2 stitched map where Stage 1 flagged, else Stage 1 map.
        hybrid_maps = [
            s2_m if s2_m is not None else s1_m
            for s1_m, s2_m in zip(s1_maps, s2_maps, strict=True)
        ]

        # Calibrate pixel threshold strictly on val hybrid maps.
        cal_px: dict[str, Any] = {}
        eff_px_thr = float(px_thr_override) if px_thr_override is not None else eff_img_thr
        if allow_tune and gt_masks:
            cal_px = select_pixel_validation_threshold(gt_masks, hybrid_maps, num_candidates=pixel_candidates)
            eff_px_thr = float(cal_px["threshold"])

        pms = [
            evaluate_pixel_metrics(g, m, threshold=eff_px_thr)
            for g, m in zip(gt_masks, hybrid_maps, strict=True)
        ]
        total_latencies = [a + b for a, b in zip(s1_latencies, s2_latencies, strict=True)]

        res = {
            **ev.to_dict(),
            "calibration": cal_img,
            "stage2_invoked_count": s2_invoked_count,
            "stage2_invoked_pct": round(100.0 * s2_invoked_count / len(items), 1),
            "mean_stage1_latency_ms": round(float(np.mean(s1_latencies)), 2),
            "mean_total_latency_ms": round(float(np.mean(total_latencies)), 2),
            "pixel_threshold": round(eff_px_thr, 6),
            "pixel_calibration": cal_px,
            "pixel_mask_count": len(pms),
            "mean_pixel_auroc": round(float(np.mean([p.pixel_auroc for p in pms if p.pixel_auroc is not None])), 4),
            "mean_pixel_ap": round(float(np.mean([p.pixel_ap for p in pms if p.pixel_ap is not None])), 4),
            "mean_pro_auc": round(float(np.mean([p.pro_auc for p in pms if p.pro_auc is not None])), 4),
            "mean_pixel_iou": round(float(np.mean([p.iou for p in pms])), 4),
            "mean_pixel_dice": round(float(np.mean([p.dice for p in pms])), 4),
        }
        return res, eff_img_thr, eff_px_thr

    val_res, img_thr, px_thr = _run_split(val_items, "val", None, None, allow_tune=True)
    test_res = None
    if test_items:
        test_res, _, _ = _run_split(test_items, "test", img_thr, px_thr, allow_tune=False)

    rss_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)
    report: dict[str, Any] = {
        "dataset": ds_dir.name,
        "pipeline": "hybrid_two_stage",
        "include_test": include_test,
        "stage1_config": {"image_size": 512, "grid_size": 32, "bank": 4096, "pixel_smooth_sigma": pixel_smooth_sigma},
        "stage2_config": {"tile_size": tile_size, "overlap": overlap, "tile_target_size": 256, "tile_grid_size": 16, "bank": 4096},
        "stage1_fit": s1_fit,
        "stage2_fit": s2_fit,
        "stage1_fit_seconds": s1_fit_s,
        "stage2_fit_seconds": s2_fit_s,
        "process_rss_mb": rss_mb,
        "selected_image_threshold": img_thr,
        "selected_pixel_threshold": px_thr,
        "val": val_res,
        "test": test_res,
    }
    if output_path is not None:
        safe_out = ensure_within_root(output_path, root=settings.root)
        safe_out.parent.mkdir(parents=True, exist_ok=True)
        safe_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="AEGIS Phase 15 hybrid two-stage experiment")
    parser.add_argument("--dataset", default="data/datasets/visa_pcb1")
    parser.add_argument("--include-test", action="store_true")
    parser.add_argument("--output", default="data/reports/phase15_hybrid_val.json")
    args = parser.parse_args()
    report = run_hybrid_experiment(
        dataset_dir=Path(args.dataset),
        include_test=args.include_test,
        output_path=Path(args.output),
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
