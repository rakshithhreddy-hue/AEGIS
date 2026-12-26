"""Regression tests for Phase 24: dataset mask reliability & adaptive feature selection."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from aegis.engines.datasets import resolve_ground_truth_mask
from aegis.engines.model_selection import (
    POLICY_PRESETS,
    CandidateConfig,
    CandidateResult,
    _rank_key,
    compute_config_fingerprint,
    compute_dataset_fingerprint,
    select_best_extractor,
)


def _make_img(path: Path, seed: int, defect: bool = False) -> None:
    rng = np.random.default_rng(seed)
    img = rng.integers(90, 140, (64, 64, 3), dtype=np.uint8)
    if defect:
        img[20:40, 20:40] = 245
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)


def _make_synth_dataset(ds_dir: Path) -> None:
    for i in range(4):
        _make_img(ds_dir / "train" / "normal" / f"tr_{i}.png", seed=10 + i, defect=False)
    for i in range(3):
        _make_img(ds_dir / "val" / "normal" / f"vn_{i}.png", seed=100 + i, defect=False)
    for i in range(3):
        _make_img(ds_dir / "val" / "anomaly" / f"va_{i}.png", seed=200 + i, defect=True)
        mask = np.zeros((64, 64), dtype=np.uint8)
        mask[20:40, 20:40] = 255
        gt_dir = ds_dir / "ground_truth" / "val"
        gt_dir.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(gt_dir / f"va_{i}.png"), mask)


def test_resolve_ground_truth_mask_conventions_and_errors(tmp_path: Path):
    ds = tmp_path / "ds"
    gt = ds / "ground_truth" / "val"
    gt.mkdir(parents=True)
    img_p = ds / "val" / "anomaly" / "sample.png"
    _make_img(img_p, seed=1, defect=True)

    # Missing
    m, st = resolve_ground_truth_mask(ds, "val", img_p, expected_hw=(64, 64))
    assert m is None and st == "missing"

    # <stem>_mask.png
    mask_arr = np.full((64, 64), 1, dtype=np.uint8)
    cv2.imwrite(str(gt / "sample_mask.png"), mask_arr)
    m, st = resolve_ground_truth_mask(ds, "val", img_p, expected_hw=(64, 64))
    assert st == "matched" and m is not None and int(m.max()) == 255

    # Ambiguous when both <stem>.png and <stem>_mask.png exist
    cv2.imwrite(str(gt / "sample.png"), mask_arr)
    m, st = resolve_ground_truth_mask(ds, "val", img_p, expected_hw=(64, 64))
    assert m is None and st == "rejected_ambiguous"

    # Dimension mismatch
    (gt / "sample_mask.png").unlink()
    m, st = resolve_ground_truth_mask(ds, "val", img_p, expected_hw=(32, 32))
    assert m is None and st == "rejected_dimension_mismatch"

    # Corrupt mask
    (gt / "sample.png").write_bytes(b"not-a-png")
    m, st = resolve_ground_truth_mask(ds, "val", img_p, expected_hw=(64, 64))
    assert m is None and st == "rejected_corrupt"


def test_model_selection_rejects_test_split_and_insufficient_data(tmp_path: Path):
    ds = tmp_path / "ds"
    _make_synth_dataset(ds)

    with pytest.raises(ValueError, match="validation split only"):
        select_best_extractor(ds, split="test")

    empty_ds = tmp_path / "empty_ds"
    (empty_ds / "train" / "normal").mkdir(parents=True)
    _make_img(empty_ds / "train" / "normal" / "a.png", seed=1)
    rec = select_best_extractor(empty_ds)
    assert rec.status == "insufficient_data"
    assert rec.recommended_extractor is None


def test_model_selection_isolation_resource_exclusion_and_staleness(tmp_path: Path):
    ds = tmp_path / "ds"
    _make_synth_dataset(ds)

    cands = [
        CandidateConfig(extractor="nonexistent_ext", image_size=64, grid_size=8, max_memory_patches=64),
        CandidateConfig(
            extractor="multiscale_texture_v1",
            image_size=64,
            grid_size=8,
            max_memory_patches=64,
            min_free_ram_gb=100.0,
        ),
    ]
    rec = select_best_extractor(ds, candidates=cands, available_ram_gb=1.0)
    assert rec.status == "no_eligible_candidates"
    assert rec.candidates[0]["status"] == "unavailable"
    assert rec.candidates[1]["status"] == "excluded_resource"

    # Valid run with multiscale_texture_v1
    valid_cands = [
        CandidateConfig(
            extractor="multiscale_texture_v1",
            image_size=64,
            grid_size=8,
            max_memory_patches=64,
            min_free_ram_gb=0.1,
        )
    ]
    rec_ok = select_best_extractor(ds, candidates=valid_cands, available_ram_gb=1.0)
    assert rec_ok.status in ("recommended", "insufficient_performance")
    assert len(rec_ok.candidates) == 1
    assert rec_ok.candidates[0]["mask_audit"]["matched_masks"] == 3

    # Stale detection
    tr = sorted((ds / "train" / "normal").glob("*.*"))
    va = sorted((ds / "val" / "normal").glob("*.*")) + sorted((ds / "val" / "anomaly").glob("*.*"))
    ds_fp = compute_dataset_fingerprint(tr, va)
    cfg_fp = compute_config_fingerprint(valid_cands, POLICY_PRESETS["balanced"], 42)
    assert rec_ok.is_stale(ds_fp, cfg_fp) is False
    assert rec_ok.is_stale("different_fp", cfg_fp) is True
    assert rec_ok.is_stale(ds_fp, "different_cfg") is True


def test_deterministic_tie_breaking():
    r1 = CandidateResult(
        extractor="a",
        algorithm="patchcore_lite",
        status="evaluated",
        eligible=True,
        accepted=True,
        metrics={"auroc": 0.9, "average_precision": 0.9, "f1": 0.85, "fpr": 0.1},
        mean_latency_ms=50.0,
    )
    r2 = CandidateResult(
        extractor="b",
        algorithm="patchcore_lite",
        status="evaluated",
        eligible=True,
        accepted=True,
        metrics={"auroc": 0.9, "average_precision": 0.9, "f1": 0.85, "fpr": 0.2},
        mean_latency_ms=40.0,
    )
    assert _rank_key(r1, "balanced") < _rank_key(r2, "balanced")


def test_cli_path_confinement():
    aegis_root = Path(__file__).resolve().parents[2]
    proc = subprocess.run(
        [sys.executable, "scripts/select_extractor.py", "--dataset", "../outside"],
        check=False,
        cwd=str(aegis_root),
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert proc.returncode != 0
