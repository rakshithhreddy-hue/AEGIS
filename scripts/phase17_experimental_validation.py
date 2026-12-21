"""Phase 17: Validation-only evaluation of experimental structural & novelty engines.

Evaluates on real VisA PCB1 (`train/normal` fit, `val` evaluation ONLY — never touches `test`):
  - `StructuralLayoutChecker` (`AEGIS-REQ-14`, foreground connected components)
  - `LightweightNoveltyDetector` (`AEGIS-REQ-15`, MobileNetV3-Small global LOO-NN ratio)
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import psutil
from aegis.core.config import get_settings
from aegis.core.paths import ensure_within_root
from aegis.engines.datasets import build_dataset_manifest
from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.novelty import LightweightNoveltyDetector
from aegis.engines.preprocessing import preprocess_image
from aegis.engines.structural import StructuralLayoutChecker


def main() -> int:
    settings = get_settings()
    ds_dir = (settings.root / "data" / "datasets" / "visa_pcb1").resolve()
    manifest = build_dataset_manifest(
        ds_dir, name="visa_pcb1", version="cli", license_name="CC-BY-4.0", aegis_root=settings.root
    )
    train_items = [it for it in manifest.items if it.split == "train" and it.label == "normal"]
    val_items = [it for it in manifest.items if it.split == "val"]

    # Load train/normal images (resized to 512px letterbox for bounded RAM)
    train_rgbs: list[np.ndarray] = []
    for it in train_items:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        lb, _ = preprocess_image(rgb, target_size=512)
        train_rgbs.append(lb)

    val_rgbs: list[np.ndarray] = []
    val_labels: list[int] = []
    for it in val_items:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        lb, _ = preprocess_image(rgb, target_size=512)
        val_rgbs.append(lb)
        val_labels.append(1 if it.label == "anomaly" else 0)

    # 1. StructuralLayoutChecker (AEGIS-REQ-14)
    checker = StructuralLayoutChecker(min_area_ratio=0.005, max_centroid_shift=0.08, max_area_delta_ratio=0.25)
    t0 = time.perf_counter()
    s_fit = checker.fit(train_rgbs)
    s_fit_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    s_scores: list[float] = []
    s_preds: list[int] = []
    s_lat: list[float] = []
    s_violations: dict[str, int] = {}
    for rgb in val_rgbs:
        t1 = time.perf_counter()
        res = checker.check(rgb)
        s_lat.append((time.perf_counter() - t1) * 1000.0)
        flagged = 1 if res.status == "structural_anomaly" else 0
        s_preds.append(flagged)
        s_scores.append(float(max(res.area_delta_ratio, res.max_centroid_shift)))
        for v in res.violations:
            key = v.split(":", 1)[0]
            s_violations[key] = s_violations.get(key, 0) + 1

    tp = sum(1 for y, p in zip(val_labels, s_preds, strict=True) if y == 1 and p == 1)
    tn = sum(1 for y, p in zip(val_labels, s_preds, strict=True) if y == 0 and p == 0)
    fp = sum(1 for y, p in zip(val_labels, s_preds, strict=True) if y == 0 and p == 1)
    fn = sum(1 for y, p in zip(val_labels, s_preds, strict=True) if y == 1 and p == 0)
    prec = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
    rec = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
    fpr = round(fp / (fp + tn), 4) if (fp + tn) else 0.0

    # 2. LightweightNoveltyDetector (AEGIS-REQ-15) reusing cached MobileNetV3-Small
    ext = get_feature_extractor("mobilenet_v3_small_v1", grid_size=16)
    train_feats = [ext.extract(rgb) for rgb in train_rgbs]
    novelty = LightweightNoveltyDetector(novelty_ratio_threshold=2.0)
    n_fit = novelty.fit(train_feats)
    del train_feats, train_rgbs

    n_ratios: list[float] = []
    n_lat: list[float] = []
    for rgb in val_rgbs:
        t1 = time.perf_counter()
        feat = ext.extract(rgb)
        nr = novelty.score(feat)
        n_lat.append((time.perf_counter() - t1) * 1000.0)
        n_ratios.append(float(nr.novelty_ratio))

    n_default_ev = evaluate_predictions(val_labels, n_ratios, threshold=2.0, latencies_ms=n_lat)
    n_cal = select_validation_threshold(val_labels, n_ratios, method="youden")
    n_youden_ev = evaluate_predictions(val_labels, n_ratios, threshold=float(n_cal["threshold"]), latencies_ms=n_lat)

    out = {
        "dataset": "visa_pcb1",
        "split": "val_only",
        "val_sample_count": len(val_labels),
        "process_rss_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "structural": {
            "fit": s_fit,
            "fit_ms": s_fit_ms,
            "mean_latency_ms": round(float(np.mean(s_lat)), 3),
            "tp": tp,
            "tn": tn,
            "fp": fp,
            "fn": fn,
            "precision": prec,
            "recall": rec,
            "fpr": fpr,
            "violation_counts": s_violations,
        },
        "novelty": {
            "fit": n_fit,
            "default_threshold_2_0": n_default_ev.to_dict(),
            "youden_calibrated": n_youden_ev.to_dict(),
            "youden_info": n_cal,
        },
    }
    safe_out = ensure_within_root(Path("data/reports/phase17_experimental_val.json"), root=settings.root)
    safe_out.parent.mkdir(parents=True, exist_ok=True)
    safe_out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
