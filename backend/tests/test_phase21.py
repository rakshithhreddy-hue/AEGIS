"""Regression tests for Phase 21: validation-only calibrate_novelty_record() helper (DEF-015)."""

from __future__ import annotations

import numpy as np
import pytest

from aegis.engines.novelty import (
    LightweightNoveltyDetector,
    calibrate_novelty_record,
    check_novelty_calibration_compatibility,
)


def test_calibrate_novelty_record_enforces_val_only_and_fingerprint():
    rng = np.random.default_rng(21)
    normals = [rng.normal(1.0, 0.05, (8, 8, 6)).astype(np.float32) for _ in range(10)]
    val_norm = [rng.normal(1.0, 0.05, (8, 8, 6)).astype(np.float32) for _ in range(5)]
    val_anom = [rng.normal(1.3, 0.05, (8, 8, 6)).astype(np.float32) for _ in range(5)]

    det = LightweightNoveltyDetector()
    det.fit(normals)

    rec = calibrate_novelty_record(
        calibration_id="cal_p21_synth",
        detector=det,
        val_labels=[0] * 5 + [1] * 5,
        val_tensors=val_norm + val_anom,
        primary_model_id="m_p21",
        feature_extractor="multiscale_texture_v1",
        detector_algorithm="patchcore_lite",
        product_category="pcb1",
        preprocessing_version="letterbox_v1",
        image_size=128,
        grid_size=8,
        reference_dataset="synth_val",
        validation_split="val",
        threshold_method="youden",
    )

    assert rec.validation_split == "val"
    assert rec.experimental is True
    assert rec.threshold > 0.0
    assert rec.threshold != 2.0
    assert len(rec.compatibility_fingerprint) == 64
    assert rec.validation_metrics["auroc"] == 1.0

    ok, reason = check_novelty_calibration_compatibility(
        rec,
        model_id="m_p21",
        feature_extractor="multiscale_texture_v1",
        detector_algorithm="patchcore_lite",
        image_size=128,
        grid_size=8,
        preprocessing_version="letterbox_v1",
        product_category="pcb1",
    )
    assert ok is True and reason == "compatible"

    with pytest.raises(ValueError, match="validation_split='val'"):
        calibrate_novelty_record(
            calibration_id="bad_split",
            detector=det,
            val_labels=[0] * 5 + [1] * 5,
            val_tensors=val_norm + val_anom,
            primary_model_id="m_p21",
            feature_extractor="multiscale_texture_v1",
            detector_algorithm="patchcore_lite",
            product_category="pcb1",
            preprocessing_version="letterbox_v1",
            image_size=128,
            grid_size=8,
            reference_dataset="synth_val",
            validation_split="test",
        )
    with pytest.raises(ValueError, match="product_category is required"):
        calibrate_novelty_record(
            calibration_id="bad_cat",
            detector=det,
            val_labels=[0] * 5 + [1] * 5,
            val_tensors=val_norm + val_anom,
            primary_model_id="m_p21",
            feature_extractor="multiscale_texture_v1",
            detector_algorithm="patchcore_lite",
            product_category="",
            preprocessing_version="letterbox_v1",
            image_size=128,
            grid_size=8,
            reference_dataset="synth_val",
        )
