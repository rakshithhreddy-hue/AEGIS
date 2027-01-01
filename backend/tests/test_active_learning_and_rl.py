"""Tests for human-reviewed active learning and experimental RL triage policy."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from aegis.engines.active_learning import (
    AcquisitionCandidate,
    ActiveLearningQueue,
    approve_candidate,
    compute_uncertainty_scores,
    score_acquisition,
    select_informative_candidates,
)
from aegis.engines.rl_triage import (
    ACTION_ESCALATE_REVIEW,
    TriageCostMatrix,
    bayes_optimal_triage_actions,
    build_triage_state,
    evaluate_triage_policy,
    train_reinforce_triage_policy,
)


def test_active_learning_uncertainty_and_no_auto_labeling(tmp_path: Path) -> None:
    top1, margin, ent = compute_uncertainty_scores([0.5, 0.45, 0.05])
    assert top1 == 0.5
    assert margin == pytest.approx(0.05, abs=1e-4)
    assert ent > 0.6

    s_unc, r_unc = score_acquisition([0.4, 0.35, 0.25], model_disagreement=True, is_confirmed_error=True)
    s_conf, _ = score_acquisition([0.98, 0.01, 0.01])
    assert s_unc > s_conf
    assert "model_or_saliency_disagreement" in r_unc
    assert "verified_fp_or_fn" in r_unc

    cand = AcquisitionCandidate(
        sample_id="S-01",
        rel_path="data/datasets/example.jpg",
        sha256="abc123",
        source="unit_test",
        predicted_label="burn",
        predicted_confidence=0.45,
        runner_up_label="oxidation",
        runner_up_confidence=0.40,
        margin=0.05,
        entropy=0.80,
        model_disagreement=True,
        ood_detected=False,
        acquisition_score=s_unc,
        reason=r_unc,
    )
    # Deduplicates by SHA-256 and selects highest priority
    selected = select_informative_candidates([cand, cand], budget=5)
    assert len(selected) == 1

    # Human approval requires reviewer and verified label (blocks blank auto-labeling)
    with pytest.raises(ValueError):
        approve_candidate(cand, reviewer="", verified_label="burn")
    with pytest.raises(ValueError):
        approve_candidate(cand, reviewer="inspector_1", verified_label="")

    approved = approve_candidate(cand, reviewer="inspector_1", verified_label="oxidation", verified_bbox=[10, 20, 30, 40])
    assert approved.review_status == "approved"
    assert approved.verified_label == "oxidation"

    q = ActiveLearningQueue(items=[cand, approved])
    # Export blocks forbidden external challenge hashes!
    exp = q.export_approved_for_training(tmp_path / "approved.json", root=tmp_path, forbidden_hashes={"abc123"})
    assert exp["approved_exported_count"] == 0
    assert exp["blocked_external_challenge_leakage"] == 1

    exp_ok = q.export_approved_for_training(tmp_path / "approved_ok.json", root=tmp_path, forbidden_hashes=set())
    assert exp_ok["approved_exported_count"] == 1


def test_rl_triage_reinforce_and_hard_safety_escalation() -> None:
    rng = np.random.default_rng(123)
    n = 120
    # Synthetic probabilities: half clearly normal, half clearly defect/borderline
    probs = np.zeros((n, 10), dtype=np.float32)
    y = np.zeros(n, dtype=np.int64)
    crit = np.zeros(n, dtype=bool)
    for i in range(n):
        if i < 50:
            probs[i, 0] = 0.94
            probs[i, 1:] = 0.06 / 9
            y[i] = 0
        elif i < 70:
            probs[i, 0] = 0.50
            probs[i, 1] = 0.45
            probs[i, 2:] = 0.05 / 8
            y[i] = int(rng.random() < 0.6)
            crit[i] = bool(y[i] == 1)
        else:
            probs[i, 0] = 0.05
            probs[i, 4] = 0.90
            probs[i, [1, 2, 3, 5, 6, 7, 8, 9]] = 0.05 / 8
            y[i] = 1
            crit[i] = True

    states = np.stack([build_triage_state(p) for p in probs], axis=0)
    cm = TriageCostMatrix(fn_cost=-100.0, fp_cost=-25.0, review_cost=-5.0, critical_fn_multiplier=1.5)
    policy, hist = train_reinforce_triage_policy(states, y, crit, cost_matrix=cm, episodes=40, lr=0.1, seed=7)
    assert len(hist) >= 3

    # Hard safety invariant: OOD / markup / composite ALWAYS escalate to human review
    for flag_idx in (6, 7, 8):
        s_flag = np.array([1.0, 0.01, 0.99, 0.98, 0.02, 0.0, 0.0, 0.0, 0.0], dtype=np.float32)
        s_flag[flag_idx] = 1.0
        act, pr = policy.predict_action(s_flag, deterministic=True)
        assert act == ACTION_ESCALATE_REVIEW
        assert pr[ACTION_ESCALATE_REVIEW] == 1.0

    # Evaluation helper returns coherent metrics
    bayes_a = bayes_optimal_triage_actions(1.0 - probs[:, 0], probs[:, 1] + probs[:, 4] + probs[:, 8], cm)
    res_b = evaluate_triage_policy(bayes_a, y, crit, cm, "bayes")
    assert res_b["sample_count"] == n
    assert res_b["total_cost_per_1000_boards"] >= 0.0
