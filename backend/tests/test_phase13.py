"""Tests for Phase 13: optional anomaly-map Gaussian smoothing preserves image detection."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import cv2
import numpy as np


def _load_run_benchmark():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "run_benchmark.py"
    spec = importlib.util.spec_from_file_location("run_benchmark", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_synthetic_dataset(root: Path) -> Path:
    rng = np.random.default_rng(7)
    for split, label, count in [
        ("train", "normal", 3),
        ("val", "normal", 2),
        ("val", "anomaly", 2),
        ("test", "normal", 2),
        ("test", "anomaly", 2),
    ]:
        out_dir = root / split / label
        out_dir.mkdir(parents=True, exist_ok=True)
        for i in range(count):
            img = np.clip(rng.normal(128, 18, (64, 64, 3)), 0, 255).astype(np.uint8)
            stem = f"{label}_{i}"
            if label == "anomaly":
                img[20:40, 20:40] = (235, 30, 30)
                gt_dir = root / "ground_truth" / split
                gt_dir.mkdir(parents=True, exist_ok=True)
                mask = np.zeros((64, 64), dtype=np.uint8)
                mask[20:40, 20:40] = 255
                cv2.imwrite(str(gt_dir / f"{stem}.png"), mask)
            cv2.imwrite(str(out_dir / f"{stem}.png"), img)
    return root


def test_pixel_smooth_sigma_preserves_image_metrics(tmp_path: Path):
    ds = _make_synthetic_dataset(tmp_path / "synth_p13")
    mod = _load_run_benchmark()

    base = mod.run_benchmark(
        dataset_dir=ds,
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        image_size=64,
        grid_size=8,
        calibrate_pixel=True,
        pixel_smooth_sigma=0.0,
    )
    smoothed = mod.run_benchmark(
        dataset_dir=ds,
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        image_size=64,
        grid_size=8,
        calibrate_pixel=True,
        pixel_smooth_sigma=2.0,
    )

    assert base["pixel_smooth_sigma"] == 0.0
    assert smoothed["pixel_smooth_sigma"] == 2.0
    assert smoothed["selected_threshold"] == base["selected_threshold"]
    assert smoothed["test"]["auroc"] == base["test"]["auroc"]
    assert smoothed["test"]["average_precision"] == base["test"]["average_precision"]
    assert smoothed["test"]["f1"] == base["test"]["f1"]
    assert smoothed["test"]["pixel_calibration"] == {}
