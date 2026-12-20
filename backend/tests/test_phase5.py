"""Tests for Phase 5: Pixel-AP, AU-PRO, CSV benchmark export, and experimental structural checker."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from aegis.core import config as config_mod
from aegis.engines.evaluation import compute_pro_auc, evaluate_pixel_metrics
from aegis.engines.structural import StructuralLayoutChecker


def _make_layout(rects: list[tuple[int, int, int, int]]) -> np.ndarray:
    img = np.full((200, 200, 3), 240, dtype=np.uint8)
    for x, y, w, h in rects:
        cv2.rectangle(img, (x, y), (x + w, y + h), (40, 40, 40), -1)
    return img


def test_pixel_ap_and_pro_auc():
    gt = np.zeros((64, 64), dtype=np.uint8)
    gt[10:25, 10:25] = 1
    gt[40:55, 40:55] = 1
    score = np.full((64, 64), 0.1, dtype=np.float32)
    score[10:25, 10:25] = 2.0
    score[40:55, 40:55] = 1.8

    pro = compute_pro_auc(gt, score, max_fpr=0.30, num_thresholds=30)
    assert pro is not None
    assert pro > 0.85

    pm = evaluate_pixel_metrics(gt, score, threshold=1.0)
    assert pm.pixel_auroc == 1.0
    assert pm.pixel_ap == 1.0
    assert pm.pro_auc is not None and pm.pro_auc > 0.85


def test_structural_layout_checker_detects_missing_extra_displaced():
    base_rects = [(20, 30, 30, 30), (130, 30, 30, 30), (75, 130, 30, 30)]
    checker = StructuralLayoutChecker(max_centroid_shift=0.06, max_area_delta_ratio=0.20)
    fit_info = checker.fit([_make_layout(base_rects), _make_layout(base_rects)])
    assert fit_info["experimental"] is True
    assert fit_info["expected_count"] == 3

    # Normal matches
    ok = checker.check(_make_layout(base_rects))
    assert ok.status == "normal"
    assert ok.violations == []

    # Missing component
    missing = checker.check(_make_layout(base_rects[:2]))
    assert missing.status == "structural_anomaly"
    assert any("missing_component" in v for v in missing.violations)

    # Extra component
    extra = checker.check(_make_layout([*base_rects, (150, 150, 25, 25)]))
    assert extra.status == "structural_anomaly"
    assert any("extra_component" in v for v in extra.violations)

    # Displaced component
    shifted_rects = [(20, 30, 30, 30), (130, 30, 30, 30), (120, 130, 30, 30)]
    displaced = checker.check(_make_layout(shifted_rects))
    assert displaced.status == "structural_anomaly"
    assert any("displaced_component" in v for v in displaced.violations)


def test_benchmark_cli_writes_csv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AEGIS_ROOT", str(tmp_path))
    config_mod._settings = None
    scripts_dir = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts_dir))
    import run_benchmark as rb

    def make_png(seed: int, defect: bool = False) -> bytes:
        rng = np.random.default_rng(seed)
        arr = np.full((256, 256, 3), 130, dtype=np.float32)
        arr += rng.normal(0, 14, (256, 1, 1))
        arr += rng.normal(0, 6, (256, 256, 1))
        u8 = np.clip(arr, 0, 255).astype(np.uint8)
        if defect:
            cv2.rectangle(u8, (130, 120), (190, 180), (20, 20, 20), -1)
        ok, buf = cv2.imencode(".png", cv2.cvtColor(u8, cv2.COLOR_RGB2BGR))
        assert ok
        return buf.tobytes()

    ds = tmp_path / "data" / "datasets" / "mini_csv"
    for split, sub, seed, defect in [
        ("train", "normal", 1, False),
        ("val", "normal", 2, False),
        ("val", "anomaly", 3, True),
        ("test", "normal", 4, False),
        ("test", "anomaly", 5, True),
    ]:
        p = ds / split / sub
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{split}_{sub}_{seed}.png").write_bytes(make_png(seed, defect=defect))
        if defect:
            gt_dir = ds / "ground_truth" / split
            gt_dir.mkdir(parents=True, exist_ok=True)
            mask = np.zeros((256, 256), dtype=np.uint8)
            cv2.rectangle(mask, (130, 120), (190, 180), 255, -1)
            cv2.imwrite(str(gt_dir / f"{split}_{sub}_{seed}.png"), mask)

    out_json = tmp_path / "data" / "reports" / "p5.json"
    out_csv = tmp_path / "data" / "reports" / "p5.csv"
    report = rb.run_benchmark(
        dataset_dir=ds,
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        output_path=out_json,
        csv_path=out_csv,
    )
    assert out_json.exists()
    assert out_csv.exists()
    csv_text = out_csv.read_text(encoding="utf-8")
    assert "mean_pro_auc" in csv_text
    assert "mean_pixel_ap" in csv_text
    assert report["test"]["mean_pixel_ap"] is not None
    config_mod._settings = None


def test_pro_auc_edge_cases_and_validation():
    # Perfectly separated multi-region map -> AU-PRO near 1.0
    gt = np.zeros((64, 64), dtype=np.uint8)
    gt[5:15, 5:15] = 1
    gt[45:55, 45:55] = 1
    sep = np.zeros((64, 64), dtype=np.float32)
    sep[gt == 1] = 10.0
    assert compute_pro_auc(gt, sep, max_fpr=0.30, num_thresholds=20) == 1.0
    assert compute_pro_auc(gt, sep, max_fpr=1.0, num_thresholds=20) == 1.0

    # Completely overlapping uniform score map -> None (constant scores)
    assert compute_pro_auc(gt, np.ones((64, 64), dtype=np.float32)) is None

    # Random overlapping score map stays bounded in [0, 1] and well below 1.0
    rng = np.random.default_rng(42)
    overlap = rng.uniform(0.0, 1.0, (64, 64)).astype(np.float32)
    pro_overlap = compute_pro_auc(gt, overlap, max_fpr=0.30, num_thresholds=30)
    assert pro_overlap is not None
    assert 0.0 <= pro_overlap < 0.7

    # Single-class masks return None rather than misleading numbers
    assert compute_pro_auc(np.zeros((32, 32), dtype=np.uint8), np.arange(1024).reshape(32, 32)) is None
    assert compute_pro_auc(np.ones((32, 32), dtype=np.uint8), np.arange(1024).reshape(32, 32)) is None

    # Invalid arguments raise ValueError
    with pytest.raises(ValueError):
        compute_pro_auc(gt, sep, max_fpr=0.0)
    with pytest.raises(ValueError):
        compute_pro_auc(gt, sep, max_fpr=1.2)
    with pytest.raises(ValueError):
        compute_pro_auc(gt, sep, num_thresholds=1)
    with pytest.raises(ValueError):
        compute_pro_auc(np.zeros((0, 0)), np.zeros((0, 0)))
    with pytest.raises(ValueError):
        compute_pro_auc(np.zeros((4, 4, 3)), np.zeros((4, 4, 3)))
    bad = sep.copy()
    bad[0, 0] = np.nan
    with pytest.raises(ValueError):
        compute_pro_auc(gt, bad)


def test_structural_checker_scale_lighting_and_errors():
    base_rects = [(20, 30, 30, 30), (130, 30, 30, 30), (75, 130, 30, 30)]
    checker = StructuralLayoutChecker(max_centroid_shift=0.06, max_area_delta_ratio=0.20)
    with pytest.raises(RuntimeError):
        checker.check(_make_layout(base_rects))

    checker.fit([_make_layout(base_rects)])

    # Different image scale preserves normalized layout
    scaled = cv2.resize(_make_layout(base_rects), (400, 400), interpolation=cv2.INTER_NEAREST)
    res_scale = checker.check(scaled)
    assert res_scale.status == "normal"

    # Mild uniform lighting shift preserves Otsu foreground segmentation
    darker = np.clip(_make_layout(base_rects).astype(np.int16) - 35, 0, 255).astype(np.uint8)
    res_light = checker.check(darker)
    assert res_light.status == "normal"

    # Invalid inputs raise ValueError
    with pytest.raises(ValueError):
        checker.check(np.zeros((50, 50), dtype=np.uint8))
    with pytest.raises(ValueError):
        StructuralLayoutChecker(fg_mode="invalid").fit([_make_layout(base_rects)])
