"""Phase 13 validation-only spatial localisation diagnostic for VisA PCB1.

Strictly inspects `train/normal` and `val` splits only (never touches `test`).
Measures defect-size breakdown, foreground/background score separation,
anomalous pixel prevalence, and interpolation/smoothing sensitivity.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

from aegis.core.config import get_settings
from aegis.engines.anomaly import create_detector
from aegis.engines.datasets import build_dataset_manifest
from aegis.engines.evaluation import evaluate_pixel_metrics, select_pixel_validation_threshold
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image


def main() -> int:
    settings = get_settings()
    ds_dir = (settings.root / "data" / "datasets" / "visa_pcb1").resolve()
    manifest = build_dataset_manifest(
        ds_dir, name="visa_pcb1", version="cli", license_name="CC-BY-4.0", aegis_root=settings.root
    )
    train_items = [it for it in manifest.items if it.split == "train" and it.label == "normal"]
    val_items = [it for it in manifest.items if it.split == "val" and it.label == "anomaly"]

    extractor = get_feature_extractor("mobilenet_v3_small_v1", grid_size=32)
    detector = create_detector("patchcore_lite", {"max_memory_patches": 4096})

    train_feats = []
    for it in train_items:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        lb, _ = preprocess_image(rgb, target_size=512)
        train_feats.append(extractor.extract(lb))
    detector.fit(train_feats)

    raw_samples: list[dict] = []
    for it in val_items:
        img_path = ds_dir / it.rel_path
        gt_path = ds_dir / "ground_truth" / "val" / f"{img_path.stem}.png"
        if not gt_path.is_file():
            continue
        gt = cv2.imread(str(gt_path), cv2.IMREAD_GRAYSCALE)
        if gt is None:
            continue
        raw = img_path.read_bytes()
        _, rgb = decode_and_validate_image(raw, img_path.name, settings)
        lb, meta = preprocess_image(rgb, target_size=512)
        feats = extractor.extract(lb)
        pred = detector.predict(feats)
        full_map = inverse_map_score_map(pred.patch_score_map, meta)
        if gt.shape != full_map.shape:
            gt = cv2.resize(gt, (full_map.shape[1], full_map.shape[0]), interpolation=cv2.INTER_NEAREST)
        raw_samples.append(
            {
                "name": img_path.name,
                "gt": (gt > 0).astype(np.uint8),
                "score_map": pred.patch_score_map,
                "full_map": full_map,
                "meta": meta,
                "image_score": float(pred.image_score),
            }
        )

    # 1. Per-sample stats (baseline: linear inverse map)
    areas = [float(np.mean(s["gt"]) * 100.0) for s in raw_samples]
    gt_means = [float(np.mean(s["full_map"][s["gt"] == 1])) for s in raw_samples]
    bg_means = [float(np.mean(s["full_map"][s["gt"] == 0])) for s in raw_samples]
    bg_p99 = [float(np.percentile(s["full_map"][s["gt"] == 0], 99)) for s in raw_samples]

    # Calibrate baseline pixel threshold on val
    gt_list = [s["gt"] for s in raw_samples]
    sm_list = [s["full_map"] for s in raw_samples]
    px_cal = select_pixel_validation_threshold(gt_list, sm_list, num_candidates=32)
    thr = float(px_cal["threshold"])

    # Size buckets on val by GT mask percentage
    buckets: dict[str, list[dict]] = {"tiny (<0.2%)": [], "small (0.2-1.0%)": [], "medium (>=1.0%)": []}
    for s, area in zip(raw_samples, areas, strict=True):
        pm = evaluate_pixel_metrics(s["gt"], s["full_map"], threshold=thr)
        entry = {
            "name": s["name"],
            "gt_pct": round(area, 4),
            "pixel_auroc": pm.pixel_auroc,
            "pixel_ap": pm.pixel_ap,
            "pro_auc": pm.pro_auc,
            "iou": pm.iou,
            "dice": pm.dice,
            "prec": pm.precision,
            "rec": pm.recall,
        }
        if area < 0.2:
            buckets["tiny (<0.2%)"].append(entry)
        elif area < 1.0:
            buckets["small (0.2-1.0%)"].append(entry)
        else:
            buckets["medium (>=1.0%)"].append(entry)

    bucket_summary = {}
    for bname, items in buckets.items():
        if not items:
            continue
        bucket_summary[bname] = {
            "count": len(items),
            "mean_pixel_auroc": round(float(np.mean([x["pixel_auroc"] for x in items])), 4),
            "mean_pixel_ap": round(float(np.mean([x["pixel_ap"] for x in items])), 4),
            "mean_pro_auc": round(float(np.mean([x["pro_auc"] for x in items if x["pro_auc"] is not None])), 4),
            "mean_iou": round(float(np.mean([x["iou"] for x in items])), 4),
            "mean_dice": round(float(np.mean([x["dice"] for x in items])), 4),
            "mean_prec": round(float(np.mean([x["prec"] for x in items])), 4),
            "mean_rec": round(float(np.mean([x["rec"] for x in items])), 4),
        }

    # 2. Gaussian smoothing & interpolation sweep on val ONLY
    smoothing_results = []
    for sigma in (0.0, 2.0, 4.0, 6.0, 8.0):
        maps = []
        for s in raw_samples:
            fm = s["full_map"]
            if sigma > 0:
                fm = cv2.GaussianBlur(fm.astype(np.float32), (0, 0), sigmaX=sigma, sigmaY=sigma)
            maps.append(fm)
        cal_s = select_pixel_validation_threshold(gt_list, maps, num_candidates=32)
        t_s = float(cal_s["threshold"])
        pms = [evaluate_pixel_metrics(g, m, threshold=t_s) for g, m in zip(gt_list, maps, strict=True)]
        smoothing_results.append(
            {
                "sigma": sigma,
                "val_px_thr": round(t_s, 4),
                "mean_pixel_auroc": round(float(np.mean([p.pixel_auroc for p in pms if p.pixel_auroc is not None])), 4),
                "mean_pixel_ap": round(float(np.mean([p.pixel_ap for p in pms if p.pixel_ap is not None])), 4),
                "mean_pro_auc": round(float(np.mean([p.pro_auc for p in pms if p.pro_auc is not None])), 4),
                "mean_iou": round(float(np.mean([p.iou for p in pms])), 4),
                "mean_dice": round(float(np.mean([p.dice for p in pms])), 4),
            }
        )

    out = {
        "split": "val_only",
        "val_anomaly_masks": len(raw_samples),
        "gt_area_pct_mean": round(float(np.mean(areas)), 4),
        "gt_area_pct_min": round(float(np.min(areas)), 4),
        "gt_area_pct_max": round(float(np.max(areas)), 4),
        "mean_gt_score": round(float(np.mean(gt_means)), 4),
        "mean_bg_score": round(float(np.mean(bg_means)), 4),
        "mean_bg_p99_score": round(float(np.mean(bg_p99)), 4),
        "val_pixel_calibration": px_cal,
        "defect_size_buckets": bucket_summary,
        "smoothing_sweep": smoothing_results,
    }
    out_path = settings.root / "data" / "reports" / "phase13_val_diagnostics.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
