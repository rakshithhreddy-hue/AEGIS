"""Phase 58 metric correctness and spatial alignment regression tests."""

from __future__ import annotations

import numpy as np
import pytest

from aegis.engines.evaluation import (
    compute_pro_auc,
    evaluate_pixel_metrics,
    evaluate_predictions,
    select_validation_threshold,
)
from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image


def test_single_class_image_metrics_return_none_auroc_ap():
    ev_norm = evaluate_predictions([0, 0, 0], [0.1, 0.2, 0.3], threshold=0.5)
    assert ev_norm.auroc is None
    assert ev_norm.average_precision is None
    assert ev_norm.fpr == 0.0

    ev_anom = evaluate_predictions([1, 1, 1], [0.6, 0.7, 0.8], threshold=0.5)
    assert ev_anom.auroc is None
    assert ev_anom.average_precision is None
    assert ev_anom.recall == 1.0


def test_empty_and_full_masks_pixel_metrics():
    empty_gt = np.zeros((16, 16), dtype=np.uint8)
    scores = np.full((16, 16), 0.2, dtype=np.float32)
    pm_empty = evaluate_pixel_metrics(empty_gt, scores, threshold=0.5)
    assert pm_empty.pixel_auroc is None
    assert pm_empty.pixel_ap is None
    assert pm_empty.pro_auc is None
    assert pm_empty.iou == 1.0

    full_gt = np.ones((16, 16), dtype=np.uint8)
    pm_full = evaluate_pixel_metrics(full_gt, scores, threshold=0.5)
    assert pm_full.pixel_auroc is None
    assert pm_full.pro_auc is None
    assert pm_full.recall == 0.0


def test_constant_scores_pro_auc_is_none():
    gt = np.zeros((16, 16), dtype=np.uint8)
    gt[4:8, 4:8] = 1
    const = np.full((16, 16), 0.5, dtype=np.float64)
    assert compute_pro_auc(gt, const) is None


def test_non_finite_scores_rejected():
    with pytest.raises(ValueError, match="non-finite"):
        select_validation_threshold([0, 1], [0.1, float("nan")], method="youden")
    gt = np.zeros((8, 8), dtype=np.uint8)
    gt[2:4, 2:4] = 1
    bad = np.zeros((8, 8), dtype=np.float64)
    bad[0, 0] = float("inf")
    with pytest.raises(ValueError, match="non-finite"):
        evaluate_pixel_metrics(gt, bad, threshold=0.5)
    with pytest.raises(ValueError, match="non-finite"):
        compute_pro_auc(gt, bad)


def test_operating_point_policies_on_separable_validation_set():
    labels = [0, 0, 0, 0, 1, 1, 1, 1]
    scores = [0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.8, 0.9]
    for method in ("youden", "f1", "recall_at_min", "precision_at_min"):
        res = select_validation_threshold(labels, scores, method=method)
        assert res["calibrated_on_validation"] is True
        assert 0.1 <= float(res["threshold"]) <= 0.9


def test_inverse_map_score_map_preserves_nonsquare_alignment():
    # Non-square image (H=100, W=200) -> letterboxed to 128x128 with top/bottom padding
    rgb = np.zeros((100, 200, 3), dtype=np.uint8)
    _, meta = preprocess_image(rgb, target_size=128)
    grid = np.zeros((16, 16), dtype=np.float32)
    # Activate a patch in the top-left of the *content* region (below top padding)
    pad_top_ratio = meta.pad_top / 128.0
    row_idx = int(np.floor(pad_top_ratio * 16)) + 1
    grid[row_idx, 1] = 10.0

    mapped = inverse_map_score_map(grid, meta)
    assert mapped.shape == (100, 200)
    assert float(np.max(mapped[:25, :40])) > 5.0
    assert float(np.max(mapped[70:, 150:])) == pytest.approx(0.0, abs=1e-5)
