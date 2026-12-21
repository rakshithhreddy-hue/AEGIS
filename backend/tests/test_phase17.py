"""Regression tests for Phase 17: validation-calibrated novelty threshold & structural checks."""

from __future__ import annotations

import numpy as np

from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold
from aegis.engines.novelty import LightweightNoveltyDetector, assess_model_disagreement


def test_novelty_detector_with_validation_threshold_beats_high_default():
    rng = np.random.default_rng(17)
    # Normal cluster around 1.0 with tight spread; shifted anomaly cluster around 1.35
    normals = [rng.normal(1.0, 0.05, (8, 8, 6)).astype(np.float32) for _ in range(12)]
    val_normal = [rng.normal(1.0, 0.05, (8, 8, 6)).astype(np.float32) for _ in range(6)]
    val_anom = [rng.normal(1.25, 0.05, (8, 8, 6)).astype(np.float32) for _ in range(6)]

    det = LightweightNoveltyDetector(novelty_ratio_threshold=2.0)
    det.fit(normals)

    val_labels = [0] * len(val_normal) + [1] * len(val_anom)
    val_ratios = [det.score(x).novelty_ratio for x in val_normal + val_anom]
    cal = select_validation_threshold(val_labels, val_ratios, method="youden")

    too_high_threshold = float(max(val_ratios)) + 0.5
    ev_default = evaluate_predictions(val_labels, val_ratios, threshold=too_high_threshold)
    ev_cal = evaluate_predictions(val_labels, val_ratios, threshold=float(cal["threshold"]))

    assert ev_default.recall == 0.0
    assert ev_cal.auroc == 1.0
    assert ev_cal.f1 == 1.0
    assert float(cal["threshold"]) < too_high_threshold
    assert cal["calibrated_on_validation"] is True


def test_disagreement_flags_conflict_between_detectors():
    res = assess_model_disagreement([True, False])
    assert res["disagreement"] is True
    assert res["recommended_action"] == "human_review"
    cons = assess_model_disagreement([True, True])
    assert cons["disagreement"] is False
    assert cons["recommended_action"] == "consensus"
