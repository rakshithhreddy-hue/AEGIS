"""Tests for Phase 12: CLI --calibrate-pixel decoupled validation-only calibration."""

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
    rng = np.random.default_rng(42)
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
                img[22:38, 22:38] = (240, 20, 20)
                gt_dir = root / "ground_truth" / split
                gt_dir.mkdir(parents=True, exist_ok=True)
                mask = np.zeros((64, 64), dtype=np.uint8)
                mask[22:38, 22:38] = 255
                cv2.imwrite(str(gt_dir / f"{stem}.png"), mask)
            cv2.imwrite(str(out_dir / f"{stem}.png"), img)
    return root


def test_run_benchmark_decoupled_pixel_calibration_is_val_only(tmp_path: Path):
    ds = _make_synthetic_dataset(tmp_path / "synth_px")
    mod = _load_run_benchmark()

    base = mod.run_benchmark(
        dataset_dir=ds,
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        image_size=64,
        grid_size=8,
        calibrate_pixel=False,
    )
    cal = mod.run_benchmark(
        dataset_dir=ds,
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        image_size=64,
        grid_size=8,
        calibrate_pixel=True,
        pixel_candidates=24,
    )

    # Image-level detection metrics must be strictly preserved.
    assert cal["selected_threshold"] == base["selected_threshold"]
    assert cal["test"]["auroc"] == base["test"]["auroc"]
    assert cal["test"]["average_precision"] == base["test"]["average_precision"]
    assert cal["test"]["f1"] == base["test"]["f1"]

    # Pixel calibration must happen strictly on val, never on test.
    assert base["calibrate_pixel"] is False
    assert base["val"]["pixel_calibration"] == {}
    assert base["test"]["pixel_calibration"] == {}
    assert base["selected_pixel_threshold"] == base["selected_threshold"]

    assert cal["calibrate_pixel"] is True
    assert cal["val"]["pixel_calibration"]["calibrated_on_validation"] is True
    assert cal["val"]["pixel_calibration"]["method"] == "pixel_dice_max"
    assert cal["test"]["pixel_calibration"] == {}
    assert cal["test"]["pixel_threshold"] == round(cal["selected_pixel_threshold"], 6)
