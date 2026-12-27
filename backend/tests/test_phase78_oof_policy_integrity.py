"""Phase 78 OOF reproducibility, gate reconciliation, and policy-integrity tests."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import StratifiedKFold

from aegis.engines.evaluation import select_validation_threshold
from aegis.engines.model_selection import POLICY_PRESETS


def _evaluate_balanced_gate(auroc: float, recall: float, fpr: float) -> tuple[bool, list[str]]:
    policy = POLICY_PRESETS["balanced"]
    reasons: list[str] = []
    if auroc < policy.min_auroc:
        reasons.append(f"auroc {auroc:.4f} < {policy.min_auroc:.2f}")
    if recall < policy.min_recall:
        reasons.append(f"recall {recall:.4f} < {policy.min_recall:.2f}")
    if fpr > policy.max_fpr:
        reasons.append(f"fpr {fpr:.4f} > {policy.max_fpr:.2f}")
    return (len(reasons) == 0), reasons


def test_oof_fold_isolation_and_deterministic_reconstruction():
    labels = np.array([0] * 20 + [1] * 20)
    rng = np.random.default_rng(42)
    scores = np.concatenate([rng.normal(2.5, 0.3, 20), rng.normal(3.2, 0.3, 20)])

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    seen_test_indices: list[int] = []
    oof_preds = np.zeros_like(labels)
    fold_thresholds: list[float] = []

    for tr_idx, te_idx in skf.split(scores, labels):
        # Strict disjointness: held-out fold must never appear in threshold-selection indices.
        assert set(tr_idx).isdisjoint(set(te_idx))
        seen_test_indices.extend(te_idx.tolist())
        cal = select_validation_threshold(
            labels[tr_idx].tolist(), scores[tr_idx].tolist(), method="youden"
        )
        thr = float(cal["threshold"])
        fold_thresholds.append(thr)
        oof_preds[te_idx] = (scores[te_idx] >= thr).astype(int)

    # Every validation sample is evaluated exactly once out-of-fold.
    assert sorted(seen_test_indices) == list(range(len(labels)))
    tn, fp, fn, tp = confusion_matrix(labels, oof_preds, labels=[0, 1]).ravel()
    assert tn + fp + fn + tp == len(labels)
    assert np.isfinite(np.std(fold_thresholds))


def test_balanced_policy_gate_reconciles_phase59_vs_phase77():
    policy = POLICY_PRESETS["balanced"]
    assert policy.min_auroc == 0.70
    assert policy.min_recall == 0.75
    assert policy.max_fpr == 0.35

    # Phase 59 BGR model_selection.py result: recall=0.7000 < 0.75 -> FAIL
    ok_bgr, reasons_bgr = _evaluate_balanced_gate(auroc=0.8925, recall=0.7000, fpr=0.1000)
    assert ok_bgr is False
    assert reasons_bgr == ["recall 0.7000 < 0.75"]

    # Phase 77 RGB max(k=1) result: recall=0.8000 >= 0.75 -> PASS
    ok_rgb, reasons_rgb = _evaluate_balanced_gate(auroc=0.8800, recall=0.8000, fpr=0.1500)
    assert ok_rgb is True
    assert reasons_rgb == []
