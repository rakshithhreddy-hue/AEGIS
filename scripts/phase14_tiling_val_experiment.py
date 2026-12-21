"""Phase 14 validation-only overlap-aware tiling experiment on VisA PCB1.

Strictly uses `train/normal` for fitting and `val` for evaluation.
NEVER touches the held-out `test` split.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psutil

from aegis.core.config import get_settings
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
from aegis.engines.preprocessing import preprocess_image, stitch_tile_scores, tile_image


def main() -> int:
    settings = get_settings()
    ds_dir = (settings.root / "data" / "datasets" / "visa_pcb1").resolve()
    manifest = build_dataset_manifest(
        ds_dir, name="visa_pcb1", version="cli", license_name="CC-BY-4.0", aegis_root=settings.root
    )
    train_items = [it for it in manifest.items if it.split == "train" and it.label == "normal"]
    val_items = [it for it in manifest.items if it.split == "val"]

    tile_size = 512
    overlap = 0.25
    target_size = 256
    grid_size = 16
    max_memory_patches = 4096

    extractor = get_feature_extractor("mobilenet_v3_small_v1", grid_size=grid_size)
    detector = create_detector("patchcore_lite", {"max_memory_patches": max_memory_patches})

    # Fit on a deterministic subsample of tiles from train/normal (to stay RAM-bounded)
    # 10 train images x ~12 tiles = ~120 tiles x 256 patches = ~30k patches -> capped to 4096 bank
    t_fit0 = time.perf_counter()
    train_feats = []
    for it in train_items[::2]:  # every 2nd train image (20 images)
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        tiles, _ = tile_image(rgb, tile_size=tile_size, overlap=overlap)
        for tile in tiles[::2]:  # subsample half of tiles to stay RAM-safe
            lb, _ = preprocess_image(tile, target_size=target_size)
            train_feats.append(extractor.extract(lb))
    fit_info = detector.fit(train_feats)
    fit_seconds = round(time.perf_counter() - t_fit0, 2)
    del train_feats

    labels: list[int] = []
    scores: list[float] = []
    latencies: list[float] = []
    gt_masks: list[np.ndarray] = []
    score_maps: list[np.ndarray] = []
    tile_counts: list[int] = []

    for it in val_items:
        img_path = ds_dir / it.rel_path
        raw = img_path.read_bytes()
        _, rgb = decode_and_validate_image(raw, img_path.name, settings)
        h, w = rgb.shape[:2]

        t0 = time.perf_counter()
        tiles, specs = tile_image(rgb, tile_size=tile_size, overlap=overlap)
        tile_counts.append(len(tiles))
        tile_smaps = []
        for tile in tiles:
            lb, _ = preprocess_image(tile, target_size=target_size)
            feats = extractor.extract(lb)
            pred = detector.predict(feats)
            tile_smaps.append(pred.patch_score_map)
        stitched = stitch_tile_scores(tile_smaps, specs, orig_height=h, orig_width=w)
        # Same robust image score definition as BaseAnomalyDetector.predict()
        image_score = float(0.7 * np.max(stitched) + 0.3 * np.percentile(stitched, 95))
        latencies.append((time.perf_counter() - t0) * 1000.0)

        labels.append(1 if it.label == "anomaly" else 0)
        scores.append(image_score)

        gt_path = ds_dir / "ground_truth" / "val" / f"{img_path.stem}.png"
        if gt_path.is_file():
            gt = cv2.imread(str(gt_path), cv2.IMREAD_GRAYSCALE)
            if gt is not None:
                if gt.shape != stitched.shape:
                    gt = cv2.resize(gt, (w, h), interpolation=cv2.INTER_NEAREST)
                gt_masks.append((gt > 0).astype(np.uint8))
                score_maps.append(stitched)

    cal_img = select_validation_threshold(labels, scores, method="recall_at_min")
    ev = evaluate_predictions(labels, scores, threshold=float(cal_img["threshold"]), latencies_ms=latencies)

    cal_px = select_pixel_validation_threshold(gt_masks, score_maps, num_candidates=32)
    px_thr = float(cal_px["threshold"])
    pms = [evaluate_pixel_metrics(g, m, threshold=px_thr) for g, m in zip(gt_masks, score_maps, strict=True)]

    rss_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)
    out = {
        "split": "val_only",
        "config": {
            "tile_size": tile_size,
            "overlap": overlap,
            "tile_target_size": target_size,
            "tile_grid_size": grid_size,
            "max_memory_patches": max_memory_patches,
            "mean_tiles_per_image": round(float(np.mean(tile_counts)), 2),
        },
        "fit": fit_info,
        "fit_seconds": fit_seconds,
        "process_rss_mb": rss_mb,
        "val_image": ev.to_dict(),
        "val_image_calibration": cal_img,
        "val_pixel_calibration": cal_px,
        "val_pixel": {
            "pixel_mask_count": len(pms),
            "mean_pixel_auroc": round(float(np.mean([p.pixel_auroc for p in pms if p.pixel_auroc is not None])), 4),
            "mean_pixel_ap": round(float(np.mean([p.pixel_ap for p in pms if p.pixel_ap is not None])), 4),
            "mean_pro_auc": round(float(np.mean([p.pro_auc for p in pms if p.pro_auc is not None])), 4),
            "mean_pixel_iou": round(float(np.mean([p.iou for p in pms])), 4),
            "mean_pixel_dice": round(float(np.mean([p.dice for p in pms])), 4),
        },
    }
    out_path = settings.root / "data" / "reports" / "phase14_tiling_val_experiment.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
