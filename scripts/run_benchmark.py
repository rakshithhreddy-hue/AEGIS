"""Reproducible CLI benchmark runner supporting image-level and pixel-level metrics.

Expects dataset layout:
  <dataset_dir>/train/normal/*.png|jpg|...
  <dataset_dir>/val/{normal,anomaly}/*.png|jpg|...
  <dataset_dir>/test/{normal,anomaly}/*.png|jpg|...
Optional pixel ground-truth masks:
  <dataset_dir>/ground_truth/<split>/<stem>.png
"""

from __future__ import annotations

import argparse
import csv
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
from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image


def run_benchmark(
    dataset_dir: Path,
    algorithm: str = "patchcore_lite",
    feature_extractor: str = "multiscale_texture_v1",
    image_size: int = 256,
    grid_size: int = 16,
    calibration_method: str = "youden",
    max_memory_patches: int = 2048,
    calibrate_pixel: bool = False,
    pixel_candidates: int = 32,
    pixel_smooth_sigma: float = 0.0,
    output_path: Path | None = None,
    csv_path: Path | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    ds_dir = dataset_dir.resolve()
    manifest = build_dataset_manifest(
        ds_dir,
        name=ds_dir.name,
        version="cli",
        license_name="local",
        aegis_root=settings.root,
    )

    train_items = [it for it in manifest.items if it.split == "train" and it.label == "normal"]
    val_items = [it for it in manifest.items if it.split == "val"]
    test_items = [it for it in manifest.items if it.split == "test"]
    if not train_items:
        raise ValueError("Dataset requires at least 1 train/normal image.")

    extractor = get_feature_extractor(feature_extractor, grid_size=grid_size)
    detector = create_detector(algorithm, {"max_memory_patches": max_memory_patches})

    train_feats = []
    for it in train_items:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        lb, _ = preprocess_image(rgb, target_size=image_size)
        train_feats.append(extractor.extract(lb))
    fit_info = detector.fit(train_feats)

    def _eval_split(
        items,
        split_name: str,
        threshold: float,
        pixel_threshold: float | None = None,
        allow_tune: bool = False,
    ):
        labels: list[int] = []
        scores: list[float] = []
        latencies: list[float] = []
        gt_masks: list[np.ndarray] = []
        score_maps: list[np.ndarray] = []
        px_ious: list[float] = []
        px_dices: list[float] = []
        px_aurocs: list[float] = []
        px_aps: list[float] = []
        px_pros: list[float] = []
        for it in items:
            img_path = ds_dir / it.rel_path
            raw = img_path.read_bytes()
            _, rgb = decode_and_validate_image(raw, img_path.name, settings)
            t0 = time.perf_counter()
            lb, meta = preprocess_image(rgb, target_size=image_size)
            feats = extractor.extract(lb)
            pred = detector.predict(feats)
            latencies.append((time.perf_counter() - t0) * 1000.0)
            labels.append(1 if it.label == "anomaly" else 0)
            scores.append(float(pred.image_score))

            gt_path = ds_dir / "ground_truth" / split_name / f"{img_path.stem}.png"
            if gt_path.is_file():
                gt = cv2.imread(str(gt_path), cv2.IMREAD_GRAYSCALE)
                if gt is not None:
                    full_map = inverse_map_score_map(pred.patch_score_map, meta)
                    if pixel_smooth_sigma > 0.0:
                        full_map = cv2.GaussianBlur(
                            full_map.astype(np.float32),
                            (0, 0),
                            sigmaX=float(pixel_smooth_sigma),
                            sigmaY=float(pixel_smooth_sigma),
                        )
                    if gt.shape != full_map.shape:
                        gt = cv2.resize(
                            gt, (full_map.shape[1], full_map.shape[0]), interpolation=cv2.INTER_NEAREST
                        )
                    gt_masks.append(gt)
                    score_maps.append(full_map)

        cal_info: dict[str, Any] = {}
        eff_thr = threshold
        if allow_tune and len(set(labels)) == 2:
            cal_info = select_validation_threshold(labels, scores, method=calibration_method)
            eff_thr = float(cal_info["threshold"])

        pixel_cal_info: dict[str, Any] = {}
        eff_px_thr = float(pixel_threshold) if pixel_threshold is not None else float(threshold)
        if allow_tune and calibrate_pixel and gt_masks:
            pixel_cal_info = select_pixel_validation_threshold(
                gt_masks, score_maps, num_candidates=pixel_candidates
            )
            eff_px_thr = float(pixel_cal_info["threshold"])

        for gt, full_map in zip(gt_masks, score_maps, strict=True):
            pm = evaluate_pixel_metrics(gt, full_map, threshold=eff_px_thr)
            px_ious.append(pm.iou)
            px_dices.append(pm.dice)
            if pm.pixel_auroc is not None:
                px_aurocs.append(pm.pixel_auroc)
            if pm.pixel_ap is not None:
                px_aps.append(pm.pixel_ap)
            if pm.pro_auc is not None:
                px_pros.append(pm.pro_auc)

        ev = evaluate_predictions(labels, scores, threshold=eff_thr, latencies_ms=latencies)
        result = {
            **ev.to_dict(),
            "calibration": cal_info,
            "pixel_threshold": round(eff_px_thr, 6),
            "pixel_calibration": pixel_cal_info,
            "pixel_mask_count": len(px_ious),
            "mean_pixel_iou": round(float(np.mean(px_ious)), 4) if px_ious else None,
            "mean_pixel_dice": round(float(np.mean(px_dices)), 4) if px_dices else None,
            "mean_pixel_auroc": round(float(np.mean(px_aurocs)), 4) if px_aurocs else None,
            "mean_pixel_ap": round(float(np.mean(px_aps)), 4) if px_aps else None,
            "mean_pro_auc": round(float(np.mean(px_pros)), 4) if px_pros else None,
        }
        return result, eff_thr, eff_px_thr

    selected_thr = float(detector.threshold)
    selected_px_thr = selected_thr
    val_res = None
    if val_items:
        val_res, selected_thr, selected_px_thr = _eval_split(
            val_items, "val", selected_thr, pixel_threshold=None, allow_tune=True
        )
        if not calibrate_pixel:
            selected_px_thr = selected_thr

    test_res = None
    if test_items:
        test_res, _, _ = _eval_split(
            test_items,
            "test",
            selected_thr,
            pixel_threshold=selected_px_thr,
            allow_tune=False,
        )

    report: dict[str, Any] = {
        "dataset": ds_dir.name,
        "algorithm": algorithm,
        "feature_extractor": feature_extractor,
        "image_size": image_size,
        "grid_size": grid_size,
        "calibrate_pixel": calibrate_pixel,
        "pixel_smooth_sigma": float(pixel_smooth_sigma),
        "duplicate_count": len(manifest.duplicates),
        "leakage_hash_count": len(manifest.split_leakage),
        "process_rss_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "fit": fit_info,
        "selected_threshold": selected_thr,
        "selected_pixel_threshold": selected_px_thr,
        "score_is_calibrated": False,
        "val": val_res,
        "test": test_res,
    }
    if output_path is not None:
        safe_out = ensure_within_root(output_path, root=settings.root)
        safe_out.parent.mkdir(parents=True, exist_ok=True)
        safe_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if csv_path is not None:
        safe_csv = ensure_within_root(csv_path, root=settings.root)
        safe_csv.parent.mkdir(parents=True, exist_ok=True)
        with safe_csv.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "dataset",
                    "split",
                    "algorithm",
                    "extractor",
                    "samples",
                    "threshold",
                    "auroc",
                    "average_precision",
                    "f1",
                    "fpr",
                    "fnr",
                    "mean_pixel_auroc",
                    "mean_pixel_ap",
                    "mean_pro_auc",
                    "mean_pixel_iou",
                    "mean_pixel_dice",
                    "mean_latency_ms",
                ]
            )
            for sname in ("val", "test"):
                sr = report.get(sname)
                if not sr:
                    continue
                writer.writerow(
                    [
                        report["dataset"],
                        sname,
                        algorithm,
                        feature_extractor,
                        sr["sample_count"],
                        sr["threshold"],
                        sr["auroc"],
                        sr["average_precision"],
                        sr["f1"],
                        sr["fpr"],
                        sr["fnr"],
                        sr["mean_pixel_auroc"],
                        sr["mean_pixel_ap"],
                        sr["mean_pro_auc"],
                        sr["mean_pixel_iou"],
                        sr["mean_pixel_dice"],
                        sr["mean_latency_ms"],
                    ]
                )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="AEGIS reproducible benchmark runner")
    parser.add_argument("--dataset", required=True, help="Dataset directory path")
    parser.add_argument("--algorithm", default="patchcore_lite")
    parser.add_argument("--extractor", default="multiscale_texture_v1")
    parser.add_argument("--image-size", type=int, default=256)
    parser.add_argument("--grid-size", type=int, default=16)
    parser.add_argument("--max-memory-patches", type=int, default=2048)
    parser.add_argument(
        "--calibration",
        default="youden",
        choices=["youden", "f1", "recall_at_min", "precision_at_min"],
    )
    parser.add_argument(
        "--calibrate-pixel",
        action="store_true",
        help="Decouple pixel threshold calibration strictly on validation ground-truth masks.",
    )
    parser.add_argument(
        "--pixel-candidates",
        type=int,
        default=32,
        help="Number of candidate thresholds evaluated for validation pixel Dice calibration.",
    )
    parser.add_argument(
        "--pixel-smooth-sigma",
        type=float,
        default=0.0,
        help="Optional Gaussian smoothing sigma applied to full-resolution anomaly maps (0 disables).",
    )
    parser.add_argument("--output", default=None, help="Output JSON report path inside AEGIS_ROOT")
    parser.add_argument("--csv", default=None, help="Output CSV summary path inside AEGIS_ROOT")
    args = parser.parse_args()

    out_path = Path(args.output) if args.output else None
    csv_path = Path(args.csv) if args.csv else None
    report = run_benchmark(
        dataset_dir=Path(args.dataset),
        algorithm=args.algorithm,
        feature_extractor=args.extractor,
        image_size=args.image_size,
        grid_size=args.grid_size,
        calibration_method=args.calibration,
        max_memory_patches=args.max_memory_patches,
        calibrate_pixel=args.calibrate_pixel,
        pixel_candidates=args.pixel_candidates,
        pixel_smooth_sigma=args.pixel_smooth_sigma,
        output_path=out_path,
        csv_path=csv_path,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
