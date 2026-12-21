"""Tests for Phase 10B: PatchCore memory-bank limits and deterministic coreset sampling."""

from __future__ import annotations

import numpy as np

from aegis.engines.anomaly import PatchCoreLiteDetector


def test_patchcore_memory_bank_cap_and_determinism():
    rng = np.random.default_rng(123)
    tensors = [rng.normal(0.0, 1.0, (16, 16, 8)).astype(np.float32) for _ in range(4)]

    d1 = PatchCoreLiteDetector(max_memory_patches=256, seed=42)
    m1 = d1.fit(tensors)
    assert m1["memory_bank_patches"] == 256
    assert d1.memory_bank is not None and d1.memory_bank.shape == (256, 8)

    d2 = PatchCoreLiteDetector(max_memory_patches=256, seed=42)
    d2.fit(tensors)
    assert d2.memory_bank is not None
    assert np.array_equal(d1.memory_bank, d2.memory_bank)

    # Larger cap fits exact patch count
    d3 = PatchCoreLiteDetector(max_memory_patches=2048, seed=42)
    m3 = d3.fit(tensors)
    assert m3["memory_bank_patches"] == 4 * 16 * 16
