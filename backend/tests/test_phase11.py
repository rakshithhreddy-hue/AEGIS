"""Tests for Phase 11: decoupled validation-only pixel segmentation threshold calibration."""

from __future__ import annotations

import numpy as np
import pytest

from aegis.engines.evaluation import evaluate_pixel_metrics, select_pixel_validation_threshold


def test_select_pixel_validation_threshold_improves_iou_and_dice():
    gt = np.zeros((32, 32), dtype=np.uint8)
    gt[10:20, 10:20] = 1
    # Score map where image-level threshold (e.g. 9.5) is too high for tight mask coverage
    sm = np.full((32, 32), 1.0, dtype=np.float32)
    sm[10:20, 10:20] = 6.0

    # At image-level threshold 9.5, pixel IoU is 0.0
    pm_bad = evaluate_pixel_metrics(gt, sm, threshold=9.5)
    assert pm_bad.iou == 0.0

    # Decoupled pixel calibration finds threshold between 1.0 and 6.0 -> IoU/Dice = 1.0
    cal = select_pixel_validation_threshold([gt], [sm], num_candidates=25)
    assert cal["method"] == "pixel_dice_max"
    assert cal["calibrated_on_validation"] is True
    assert cal["val_pixel_dice"] == 1.0
    assert cal["val_pixel_iou"] == 1.0

    pm_good = evaluate_pixel_metrics(gt, sm, threshold=cal["threshold"])
    assert pm_good.iou == 1.0
    assert pm_good.dice == 1.0


def test_select_pixel_validation_threshold_validation_errors():
    gt = np.zeros((8, 8), dtype=np.uint8)
    sm = np.zeros((8, 8), dtype=np.float32)
    with pytest.raises(ValueError):
        select_pixel_validation_threshold([], [])
    with pytest.raises(ValueError):
        select_pixel_validation_threshold([gt], [sm], num_candidates=1)
    with pytest.raises(ValueError):
        select_pixel_validation_threshold([gt], [sm])  # single-class mask
    gt2 = gt.copy()
    gt2[0, 0] = 1
    sm_nan = sm.copy()
    sm_nan[0, 0] = np.nan
    with pytest.raises(ValueError):
        select_pixel_validation_threshold([gt2], [sm_nan])
