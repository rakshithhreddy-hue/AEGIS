"""Tests for Phase 10: recall/precision-constrained threshold calibration and edge cases."""

from __future__ import annotations

import numpy as np
import pytest

from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold


def test_recall_at_min_and_max_fnr_calibration():
    labels = [0, 0, 0, 0, 1, 1, 1, 1]
    scores = [1.0, 2.0, 3.0, 5.0, 4.0, 6.0, 7.0, 8.0]

    res = select_validation_threshold(labels, scores, method="recall_at_min", min_recall=1.0)
    assert res["method"] == "recall_at_min"
    assert res["calibrated_on_validation"] is True
    ev = evaluate_predictions(labels, scores, threshold=res["threshold"])
    assert ev.recall == 1.0
    assert ev.fnr == 0.0

    # max_fnr=0.25 -> target_recall=0.75
    res_fnr = select_validation_threshold(labels, scores, method="recall_at_min", max_fnr=0.25)
    ev_fnr = evaluate_predictions(labels, scores, threshold=res_fnr["threshold"])
    assert ev_fnr.recall >= 0.75
    assert ev_fnr.fnr <= 0.25


def test_precision_at_min_calibration():
    labels = [0, 0, 0, 0, 1, 1, 1, 1]
    scores = [1.0, 2.0, 3.0, 5.0, 4.0, 6.0, 7.0, 8.0]

    res = select_validation_threshold(labels, scores, method="precision_at_min", min_precision=1.0)
    assert res["method"] == "precision_at_min"
    ev = evaluate_predictions(labels, scores, threshold=res["threshold"])
    assert ev.precision == 1.0
    assert ev.fpr == 0.0


def test_calibration_validation_errors():
    labels = [0, 0, 1, 1]
    scores = [1.0, 2.0, 3.0, 4.0]
    with pytest.raises(ValueError):
        select_validation_threshold(labels, scores, method="recall_at_min", min_recall=0.0)
    with pytest.raises(ValueError):
        select_validation_threshold(labels, scores, method="precision_at_min", min_precision=1.5)
    with pytest.raises(ValueError):
        select_validation_threshold(labels, [1.0, np.nan, 3.0, 4.0], method="youden")
    with pytest.raises(ValueError):
        select_validation_threshold([0, 0, 0, 0], scores, method="recall_at_min")
    with pytest.raises(ValueError):
        select_validation_threshold(labels, scores, method="unknown_method")
