"""Phase 16: Hybrid Score Alignment & Per-Stage Pixel Calibration on VisA PCB1.

Compares alignment strategies strictly on `val` (`n=40`, `20` masks) while
keeping Stage 1 image-level decisions 100% preserved:
  1. `stage1_only`: Phase 13 baseline (full-image 512px/g32/b4096, sigma=8.0).
  2. `per_stage_threshold`: Independent val-calibrated pixel thresholds for S1 & S2.
  3. `zscore_blend_50`: Per-stage val z-score normalisation + 50/50 blend on flagged.
  4. `aligned_blend_50`: S2 z-aligned to S1 val scale + 50/50 blend on flagged.

Pass `--include-test --strategy <name>` only ONCE after freezing on validation.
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

VALID_STRATEGIES = (
    "all",
    "stage1_only",
    "per_stage_threshold",
    "zscore_blend_50",
    "aligned_blend_50",
)


def _mean_std(maps: list[np.ndarray]) -> tuple[float, float]:
    """Compute finite mean/std strictly from provided reference (validation) maps."""
    if not maps:
        raise ValueError("Cannot compute alignment statistics from an empty map list.")
    flats: list[np.ndarray] = []
    for m in maps:
        arr = np.asarray(m, dtype=np.float64)
        if arr.ndim != 2 or arr.size == 0:
            raise ValueError(f"Expected non-empty 2D score map, got shape {arr.shape}.")
        if not np.all(np.isfinite(arr)):
            raise ValueError("Score map contains non-finite (NaN/Inf) values.")
        flats.append(arr.ravel())
    flat = np.concatenate(flats)
    mu = float(np.mean(flat))
    sd = float(np.std(flat))
    return mu, (sd if sd > 1e-6 else 1.0)


def apply_alignment_strategy(
    strategy: str,
    s1_maps: list[np.ndarray],
    s2_maps: list[np.ndarray | None],
    flagged_flags: list[bool],
    mu1: float,
    sd1: float,
    mu2: float,
    sd2: float,
    thr_s1: float,
    thr_s2: float,
    thr_zb: float,
    thr_ab: float,
) -> tuple[list[np.ndarray], list[float]]:
    """Apply a frozen validation-calibrated alignment strategy without touching labels."""
    if strategy not in VALID_STRATEGIES or strategy == "all":
        raise ValueError(
            f"Unsupported strategy '{strategy}'. Choose one of: {VALID_STRATEGIES[1:]}."
        )
    if not (len(s1_maps) == len(s2_maps) == len(flagged_flags)):
        raise ValueError("s1_maps, s2_maps, and flagged_flags must have equal length.")
    if sd1 <= 0.0 or sd2 <= 0.0 or not all(np.isfinite(v) for v in (mu1, sd1, mu2, sd2)):
        raise ValueError("Alignment statistics (mu1, sd1, mu2, sd2) must be finite with sd > 0.")

    for m1, m2 in zip(s1_maps, s2_maps, strict=True):
        a1 = np.asarray(m1, dtype=np.float64)
        if a1.ndim != 2 or a1.size == 0 or not np.all(np.isfinite(a1)):
            raise ValueError("Stage 1 score map must be finite, non-empty, and 2D.")
        if m2 is not None:
            a2 = np.asarray(m2, dtype=np.float64)
            if a2.shape != a1.shape:
                raise ValueError(
                    f"Spatial shape mismatch between Stage 1 {a1.shape} and Stage 2 {a2.shape}."
                )
            if not np.all(np.isfinite(a2)):
                raise ValueError("Stage 2 score map contains non-finite (NaN/Inf) values.")

    if strategy == "zscore_blend_50":
        maps_out = [
            (0.5 * ((m1 - mu1) / sd1) + 0.5 * ((m2 - mu2) / sd2))
            if m2 is not None
            else ((m1 - mu1) / sd1)
            for m1, m2 in zip(s1_maps, s2_maps, strict=True)
        ]
        return maps_out, [float(thr_zb)] * len(s1_maps)
    if strategy == "aligned_blend_50":
        maps_out = [
            (0.5 * m1 + 0.5 * (((m2 - mu2) / sd2) * sd1 + mu1)) if m2 is not None else m1
            for m1, m2 in zip(s1_maps, s2_maps, strict=True)
        ]
        return maps_out, [float(thr_ab)] * len(s1_maps)
    if strategy == "per_stage_threshold":
        maps_out = [m2 if m2 is not None else m1 for m1, m2 in zip(s1_maps, s2_maps, strict=True)]
        thrs_out = [float(thr_s2) if f else float(thr_s1) for f in flagged_flags]
        return maps_out, thrs_out
    return list(s1_maps), [float(thr_s1)] * len(s1_maps)


def _eval_maps(
    gt_masks: list[np.ndarray],
    maps: list[np.ndarray],
    thresholds: list[float],
) -> dict[str, Any]:
    pms = [
        evaluate_pixel_metrics(g, m, threshold=float(t))
        for g, m, t in zip(gt_masks, maps, thresholds, strict=True)
    ]
    return {
        "pixel_mask_count": len(pms),
        "mean_pixel_auroc": round(float(np.mean([p.pixel_auroc for p in pms if p.pixel_auroc is not None])), 4),
        "mean_pixel_ap": round(float(np.mean([p.pixel_ap for p in pms if p.pixel_ap is not None])), 4),
        "mean_pro_auc": round(float(np.mean([p.pro_auc for p in pms if p.pro_auc is not None])), 4),
        "mean_pixel_iou": round(float(np.mean([p.iou for p in pms])), 4),
        "mean_pixel_dice": round(float(np.mean([p.dice for p in pms])), 4),
    }


def _extract_split_data(
    items,
    split_name: str,
    ds_dir: Path,
    settings,
    ext_s1,
    det_s1,
    ext_s2,
    det_s2,
    img_thr: float | None = None,
    pixel_smooth_sigma: float = 8.0,
    tile_size: int = 512,
    overlap: float = 0.25,
):
    labels: list[int] = []
    s1_scores: list[float] = []
    s1_lat: list[float] = []
    gt_masks: list[np.ndarray] = []
    s1_maps: list[np.ndarray] = []
    s2_maps: list[np.ndarray | None] = []
    flagged_mask_flags: list[bool] = []
    s2_invoked = 0

    raw_cache: list[tuple[Any, np.ndarray, float, bool]] = []
    for it in items:
        img_path = ds_dir / it.rel_path
        raw = img_path.read_bytes()
        _, rgb = decode_and_validate_image(raw, img_path.name, settings)
        h, w = rgb.shape[:2]

        t0 = time.perf_counter()
        lb, meta = preprocess_image(rgb, target_size=512)
        feats = ext_s1.extract(lb)
        pred = det_s1.predict(feats)
        s1_lat.append((time.perf_counter() - t0) * 1000.0)
        score = float(pred.image_score)
        labels.append(1 if it.label == "anomaly" else 0)
        s1_scores.append(score)

        gt_path = ds_dir / "ground_truth" / split_name / f"{img_path.stem}.png"
        has_gt = False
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
                s2_maps.append(None)
                has_gt = True
        raw_cache.append((it, rgb, score, has_gt))

    cal_img: dict[str, Any] = {}
    eff_img_thr = float(det_s1.threshold) if img_thr is None else float(img_thr)
    if img_thr is None and len(set(labels)) == 2:
        cal_img = select_validation_threshold(labels, s1_scores, method="recall_at_min")
        eff_img_thr = float(cal_img["threshold"])

    ev = evaluate_predictions(labels, s1_scores, threshold=eff_img_thr, latencies_ms=s1_lat)

    mask_idx = 0
    for _it, rgb, score, has_gt in raw_cache:
        flagged = score >= eff_img_thr
        if flagged:
            s2_invoked += 1
        if has_gt:
            flagged_mask_flags.append(flagged)
            if flagged:
                h, w = rgb.shape[:2]
                tiles, specs = tile_image(rgb, tile_size=tile_size, overlap=overlap)
                tile_smaps = []
                for tile in tiles:
                    lb_t, _ = preprocess_image(tile, target_size=256)
                    p_t = det_s2.predict(ext_s2.extract(lb_t))
                    tile_smaps.append(p_t.patch_score_map)
                s2_maps[mask_idx] = stitch_tile_scores(tile_smaps, specs, orig_height=h, orig_width=w)
            mask_idx += 1

    return {
        "ev": ev.to_dict(),
        "cal_img": cal_img,
        "img_thr": eff_img_thr,
        "s2_invoked": s2_invoked,
        "s2_invoked_pct": round(100.0 * s2_invoked / len(items), 1),
        "gt_masks": gt_masks,
        "s1_maps": s1_maps,
        "s2_maps": s2_maps,
        "flagged_mask_flags": flagged_mask_flags,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="data/datasets/visa_pcb1")
    parser.add_argument("--include-test", action="store_true")
    parser.add_argument("--strategy", default="all", choices=VALID_STRATEGIES)
    parser.add_argument("--output", default="data/reports/phase16_alignment_val.json")
    args = parser.parse_args()

    settings = get_settings()
    ds_dir = Path(args.dataset).resolve()
    manifest = build_dataset_manifest(
        ds_dir, name=ds_dir.name, version="cli", license_name="CC-BY-4.0", aegis_root=settings.root
    )
    train_items = [it for it in manifest.items if it.split == "train" and it.label == "normal"]
    val_items = [it for it in manifest.items if it.split == "val"]
    test_items = [it for it in manifest.items if it.split == "test"] if args.include_test else []

    ext_s1 = get_feature_extractor("mobilenet_v3_small_v1", grid_size=32)
    det_s1 = create_detector("patchcore_lite", {"max_memory_patches": 4096})
    s1_feats = []
    for it in train_items:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        lb, _ = preprocess_image(rgb, target_size=512)
        s1_feats.append(ext_s1.extract(lb))
    det_s1.fit(s1_feats)
    del s1_feats

    ext_s2 = get_feature_extractor("mobilenet_v3_small_v1", grid_size=16)
    det_s2 = create_detector("patchcore_lite", {"max_memory_patches": 4096})
    s2_feats = []
    for it in train_items[::2]:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        tiles, _ = tile_image(rgb, tile_size=512, overlap=0.25)
        for tile in tiles[::2]:
            lb, _ = preprocess_image(tile, target_size=256)
            s2_feats.append(ext_s2.extract(lb))
    det_s2.fit(s2_feats)
    del s2_feats

    val = _extract_split_data(val_items, "val", ds_dir, settings, ext_s1, det_s1, ext_s2, det_s2, img_thr=None)
    gt_v = val["gt_masks"]
    s1_v = val["s1_maps"]
    s2_v = val["s2_maps"]
    fl_v = val["flagged_mask_flags"]

    # Val stats for S1 and S2 (only where S2 exists)
    mu1, sd1 = _mean_std(s1_v)
    s2_valid_v = [m for m in s2_v if m is not None]
    gt_valid_v = [g for g, m in zip(gt_v, s2_v, strict=True) if m is not None]
    mu2, sd2 = _mean_std(s2_valid_v)

    # Calibrate independent thresholds on val
    cal_s1 = select_pixel_validation_threshold(gt_v, s1_v, num_candidates=32)
    thr_s1 = float(cal_s1["threshold"])
    cal_s2 = select_pixel_validation_threshold(gt_valid_v, s2_valid_v, num_candidates=32)
    thr_s2 = float(cal_s2["threshold"])

    # Strategy 1: stage1_only
    val_results: dict[str, Any] = {
        "stage1_only": _eval_maps(gt_v, s1_v, [thr_s1] * len(gt_v)),
    }

    # Strategy 2: per_stage_threshold
    ps_maps_v = [m2 if m2 is not None else m1 for m1, m2 in zip(s1_v, s2_v, strict=True)]
    ps_thrs_v = [thr_s2 if f else thr_s1 for f in fl_v]
    val_results["per_stage_threshold"] = _eval_maps(gt_v, ps_maps_v, ps_thrs_v)

    # Strategy 3: zscore_blend_50
    zb_v = [
        (0.5 * ((m1 - mu1) / sd1) + 0.5 * ((m2 - mu2) / sd2)) if m2 is not None else ((m1 - mu1) / sd1)
        for m1, m2 in zip(s1_v, s2_v, strict=True)
    ]
    cal_zb = select_pixel_validation_threshold(gt_v, zb_v, num_candidates=32)
    thr_zb = float(cal_zb["threshold"])
    val_results["zscore_blend_50"] = _eval_maps(gt_v, zb_v, [thr_zb] * len(gt_v))

    # Strategy 4: aligned_blend_50 (S2 aligned to S1 val scale)
    ab_v = [
        (0.5 * m1 + 0.5 * (((m2 - mu2) / sd2) * sd1 + mu1)) if m2 is not None else m1
        for m1, m2 in zip(s1_v, s2_v, strict=True)
    ]
    cal_ab = select_pixel_validation_threshold(gt_v, ab_v, num_candidates=32)
    thr_ab = float(cal_ab["threshold"])
    val_results["aligned_blend_50"] = _eval_maps(gt_v, ab_v, [thr_ab] * len(gt_v))

    test_result = None
    if test_items and args.strategy != "all":
        tst = _extract_split_data(
            test_items, "test", ds_dir, settings, ext_s1, det_s1, ext_s2, det_s2, img_thr=val["img_thr"]
        )
        gt_t = tst["gt_masks"]
        maps_t, thrs_t = apply_alignment_strategy(
            args.strategy,
            tst["s1_maps"],
            tst["s2_maps"],
            tst["flagged_mask_flags"],
            mu1,
            sd1,
            mu2,
            sd2,
            thr_s1,
            thr_s2,
            thr_zb,
            thr_ab,
        )
        test_result = {
            "strategy": args.strategy,
            "image": tst["ev"],
            "stage2_invoked": tst["s2_invoked"],
            "stage2_invoked_pct": tst["s2_invoked_pct"],
            "pixel": _eval_maps(gt_t, maps_t, thrs_t),
        }

    out = {
        "dataset": ds_dir.name,
        "include_test": bool(args.include_test),
        "strategy_requested": args.strategy,
        "statistics_source": "val_only",
        "score_is_calibrated": False,
        "seed": 42,
        "note": "aligned_blend_50 is affine-equivalent to zscore_blend_50.",
        "process_rss_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "val_image": val["ev"],
        "val_stage2_invoked_pct": val["s2_invoked_pct"],
        "val_stats": {
            "mu1": round(mu1, 4),
            "sd1": round(sd1, 4),
            "mu2": round(mu2, 4),
            "sd2": round(sd2, 4),
            "thr_s1": round(thr_s1, 4),
            "thr_s2": round(thr_s2, 4),
            "thr_zb": round(thr_zb, 4),
            "thr_ab": round(thr_ab, 4),
        },
        "val_strategies": val_results,
        "test": test_result,
    }
    safe_out = ensure_within_root(Path(args.output), root=settings.root)
    safe_out.parent.mkdir(parents=True, exist_ok=True)
    safe_out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
