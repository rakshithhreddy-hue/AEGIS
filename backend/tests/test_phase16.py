"""Regression tests for Phase 16: hybrid score alignment & per-stage calibration."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest


def _load_phase16():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "phase16_alignment_experiment.py"
    spec = importlib.util.spec_from_file_location("phase16_alignment_experiment", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_mean_std_zero_variance_and_validation_errors():
    mod = _load_phase16()
    const_map = np.full((12, 16), 7.5, dtype=np.float32)
    mu, sd = mod._mean_std([const_map])
    assert mu == pytest.approx(7.5)
    assert sd == 1.0  # avoids divide-by-zero

    with pytest.raises(ValueError, match="empty"):
        mod._mean_std([])
    with pytest.raises(ValueError, match="2D"):
        mod._mean_std([np.zeros((4, 4, 3), dtype=np.float32)])
    bad_nan = const_map.copy()
    bad_nan[0, 0] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        mod._mean_std([bad_nan])
    bad_inf = const_map.copy()
    bad_inf[1, 1] = np.inf
    with pytest.raises(ValueError, match="non-finite"):
        mod._mean_std([bad_inf])


def test_apply_alignment_strategy_preserves_val_only_stats_and_nonsquare():
    mod = _load_phase16()
    rng = np.random.default_rng(123)
    # Non-square (20, 32) maps
    s1_a = rng.normal(5.0, 2.0, (20, 32)).astype(np.float32)
    s1_b = rng.normal(5.0, 2.0, (20, 32)).astype(np.float32)
    s2_a = rng.normal(10.0, 4.0, (20, 32)).astype(np.float32)

    mu1, sd1 = mod._mean_std([s1_a, s1_b])
    mu2, sd2 = mod._mean_std([s2_a])

    # Unflagged sample keeps Stage 1 map untouched under per_stage_threshold
    ps_maps, ps_thrs = mod.apply_alignment_strategy(
        "per_stage_threshold",
        [s1_a, s1_b],
        [s2_a, None],
        [True, False],
        mu1,
        sd1,
        mu2,
        sd2,
        thr_s1=9.0,
        thr_s2=15.0,
        thr_zb=2.0,
        thr_ab=10.0,
    )
    assert ps_thrs == [15.0, 9.0]
    assert np.array_equal(ps_maps[0], s2_a)
    assert np.array_equal(ps_maps[1], s1_b)
    assert ps_maps[0].shape == (20, 32)

    # aligned_blend_50 is mathematically affine-equivalent to zscore_blend_50:
    # aligned = sd1 * zscore + mu1
    zb_maps, _ = mod.apply_alignment_strategy(
        "zscore_blend_50",
        [s1_a, s1_b],
        [s2_a, None],
        [True, False],
        mu1,
        sd1,
        mu2,
        sd2,
        thr_s1=9.0,
        thr_s2=15.0,
        thr_zb=2.0,
        thr_ab=mu1 + sd1 * 2.0,
    )
    ab_maps, _ = mod.apply_alignment_strategy(
        "aligned_blend_50",
        [s1_a, s1_b],
        [s2_a, None],
        [True, False],
        mu1,
        sd1,
        mu2,
        sd2,
        thr_s1=9.0,
        thr_s2=15.0,
        thr_zb=2.0,
        thr_ab=mu1 + sd1 * 2.0,
    )
    assert np.allclose(ab_maps[0], zb_maps[0] * sd1 + mu1, atol=1e-5)
    assert np.allclose(ab_maps[1], zb_maps[1] * sd1 + mu1, atol=1e-5)


def test_apply_alignment_strategy_rejects_invalid_and_mismatched_inputs():
    mod = _load_phase16()
    s1 = np.ones((10, 12), dtype=np.float32)
    s2_bad_shape = np.ones((12, 10), dtype=np.float32)

    with pytest.raises(ValueError, match="Unsupported strategy"):
        mod.apply_alignment_strategy(
            "nonexistent", [s1], [None], [False], 0.0, 1.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0
        )
    with pytest.raises(ValueError, match="Spatial shape mismatch"):
        mod.apply_alignment_strategy(
            "zscore_blend_50", [s1], [s2_bad_shape], [True], 0.0, 1.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0
        )
    with pytest.raises(ValueError, match="finite with sd > 0"):
        mod.apply_alignment_strategy(
            "zscore_blend_50", [s1], [None], [False], 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0
        )
    s1_nan = s1.copy()
    s1_nan[0, 0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        mod.apply_alignment_strategy(
            "stage1_only", [s1_nan], [None], [False], 0.0, 1.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0
        )
