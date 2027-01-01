"""EXPERIMENTAL — Contextual-Bandit Reinforcement Learning Triage Policy (`rl_triage_v1`).

Defensible RL formulation for AEGIS (distinct from supervised fine-tuning):
- Environment: Industrial PCB inspection triage cell with asymmetric economic/safety costs.
- State `s`: `[1.0, p_defect, top_conf, margin, entropy, is_critical_hint, ood_flag, markup_flag, composite_flag]`
- Actions:
    0 = AUTO_PASS
    1 = AUTO_FAIL
    2 = ESCALATE_HUMAN_REVIEW
- Reward function `R(s, a, y_true)` (default industrial cost matrix):
    - Critical defect FN (`y_true=1, a=AUTO_PASS`): `-100.0` (safety/field-escape penalty)
    - False alarm FP (`y_true=0, a=AUTO_FAIL`): `-25.0` (scrap/rework penalty)
    - Human review (`a=ESCALATE_HUMAN_REVIEW`): `-5.0` (operator triage cost; zero escape)
    - Correct AUTO_PASS (`y_true=0, a=AUTO_PASS`): `0.0`
    - Correct AUTO_FAIL (`y_true=1, a=AUTO_FAIL`): `0.0`
- Policy: Linear contextual softmax policy `pi_theta(a|s)` trained with REINFORCE + moving baseline.
- Hard safety constraint: Composite collages, markup-contaminated images, and OOD images are
  ALWAYS routed to `ESCALATE_HUMAN_REVIEW` regardless of learned policy logits.

IMPORTANT: RL triage NEVER replaces human-verified defect labels or supervised detectors.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

ACTION_AUTO_PASS = 0
ACTION_AUTO_FAIL = 1
ACTION_ESCALATE_REVIEW = 2
ACTION_NAMES = ("AUTO_PASS", "AUTO_FAIL", "ESCALATE_HUMAN_REVIEW")


@dataclass(frozen=True)
class TriageCostMatrix:
    fn_cost: float = -100.0
    fp_cost: float = -25.0
    review_cost: float = -5.0
    correct_cost: float = 0.0
    critical_fn_multiplier: float = 1.5

    def reward(self, action: int, is_defect: int, is_critical: bool = False) -> float:
        if action == ACTION_ESCALATE_REVIEW:
            return self.review_cost
        if action == ACTION_AUTO_PASS:
            if is_defect == 1:
                return self.fn_cost * (self.critical_fn_multiplier if is_critical else 1.0)
            return self.correct_cost
        if action == ACTION_AUTO_FAIL:
            return self.correct_cost if is_defect == 1 else self.fp_cost
        raise ValueError(f"Unknown triage action: {action}")


def build_triage_state(
    probs: np.ndarray,
    *,
    critical_class_ids: tuple[int, ...] = (1, 4, 8),  # burn, solder_bridge, physical_damage
    ood_flag: float = 0.0,
    markup_flag: float = 0.0,
    composite_flag: float = 0.0,
) -> np.ndarray:
    """Build normalized 9-D state vector from classifier probability distribution."""
    p = np.asarray(probs, dtype=np.float32)
    p = np.maximum(p, 0.0)
    s = float(np.sum(p))
    if s > 0.0:
        p = p / s
    p_defect = float(1.0 - p[0]) if len(p) > 0 else 0.5
    sorted_p = np.sort(p)[::-1]
    top1 = float(sorted_p[0]) if len(sorted_p) > 0 else 0.0
    top2 = float(sorted_p[1]) if len(sorted_p) > 1 else 0.0
    margin = max(0.0, top1 - top2)
    ent = float(-np.sum(p * np.log(np.maximum(p, 1e-12))) / max(math.log(max(len(p), 2)), 1e-6))
    crit = float(sum(p[i] for i in critical_class_ids if i < len(p)))
    return np.array([1.0, p_defect, top1, margin, ent, crit, ood_flag, markup_flag, composite_flag], dtype=np.float32)


def _softmax(logits: np.ndarray) -> np.ndarray:
    z = logits - np.max(logits)
    ez = np.exp(np.clip(z, -30.0, 30.0))
    return ez / np.sum(ez)


@dataclass
class RLTriagePolicy:
    weights: np.ndarray  # shape (3, 9)
    cost_matrix: TriageCostMatrix
    version: str = "rl_triage_reinforce_v1"

    def predict_action(self, state: np.ndarray, *, deterministic: bool = True, rng: np.random.Generator | None = None) -> tuple[int, np.ndarray]:
        """Select inspection triage action with hard safety escalation constraint."""
        # Hard safety guard: OOD (idx 6), markup (idx 7), or composite (idx 8) MUST escalate
        if len(state) >= 9 and (state[6] > 0.5 or state[7] > 0.5 or state[8] > 0.5):
            probs = np.array([0.0, 0.0, 1.0], dtype=np.float32)
            return ACTION_ESCALATE_REVIEW, probs
        logits = self.weights @ state
        probs = _softmax(logits)
        if deterministic:
            return int(np.argmax(probs)), probs
        gen = rng or np.random.default_rng()
        return int(gen.choice(3, p=probs)), probs

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "experimental": True,
            "action_names": list(ACTION_NAMES),
            "cost_matrix": asdict(self.cost_matrix),
            "weights": [[round(float(v), 5) for v in row] for row in self.weights],
        }


def train_reinforce_triage_policy(
    states: np.ndarray,
    y_binary: np.ndarray,
    is_critical: np.ndarray | None = None,
    *,
    cost_matrix: TriageCostMatrix | None = None,
    episodes: int = 80,
    lr: float = 0.08,
    entropy_bonus: float = 0.02,
    seed: int = 42,
) -> tuple[RLTriagePolicy, list[dict[str, float]]]:
    """Train contextual-bandit REINFORCE policy strictly on validation split."""
    cm = cost_matrix or TriageCostMatrix()
    n, d = states.shape
    crit_arr = is_critical if is_critical is not None else np.zeros(n, dtype=bool)
    rng = np.random.default_rng(seed)
    w = np.zeros((3, d), dtype=np.float64)
    # Mild safe initialization favoring human review until reward signal guides auto decisions
    w[ACTION_ESCALATE_REVIEW, 0] = 0.5
    baseline = 0.0
    history: list[dict[str, float]] = []

    for ep in range(1, episodes + 1):
        perm = rng.permutation(n)
        grad = np.zeros_like(w)
        ep_rewards = []
        for idx in perm:
            s = states[idx].astype(np.float64)
            y = int(y_binary[idx])
            crit = bool(crit_arr[idx])
            probs = _softmax(w @ s)
            a = int(rng.choice(3, p=probs))
            r = cm.reward(a, y, crit)
            ep_rewards.append(r)
            adv = (r - baseline) / 100.0
            # Policy gradient log pi(a|s)
            oh = np.zeros(3, dtype=np.float64)
            oh[a] = 1.0
            grad += adv * np.outer(oh - probs, s)
            # Entropy regularization for healthy exploration
            log_p = np.log(np.maximum(probs, 1e-12))
            grad -= entropy_bonus * np.outer(probs * (log_p - float(np.sum(probs * log_p))), s)
        grad /= max(n, 1)
        w += lr * grad
        mean_r = float(np.mean(ep_rewards))
        baseline = 0.85 * baseline + 0.15 * mean_r
        if ep in (1, 10, 20, 40, 60, episodes):
            history.append({"episode": float(ep), "mean_reward": round(mean_r, 3), "baseline": round(baseline, 3)})

    return RLTriagePolicy(weights=w.astype(np.float32), cost_matrix=cm), history


def evaluate_triage_policy(
    actions: np.ndarray,
    y_binary: np.ndarray,
    is_critical: np.ndarray | None = None,
    cost_matrix: TriageCostMatrix | None = None,
    name: str = "policy",
) -> dict[str, Any]:
    """Evaluate any triage policy (RL, Bayes optimal, or fixed threshold) under the same cost matrix."""
    cm = cost_matrix or TriageCostMatrix()
    n = len(y_binary)
    crit_arr = is_critical if is_critical is not None else np.zeros(n, dtype=bool)
    rewards = [cm.reward(int(actions[i]), int(y_binary[i]), bool(crit_arr[i])) for i in range(n)]
    total_defects = int(np.sum(y_binary == 1))
    total_normals = int(np.sum(y_binary == 0))
    escaped_fn = int(np.sum((actions == ACTION_AUTO_PASS) & (y_binary == 1)))
    false_auto_fail = int(np.sum((actions == ACTION_AUTO_FAIL) & (y_binary == 0)))
    escalated = int(np.sum(actions == ACTION_ESCALATE_REVIEW))
    return {
        "policy": name,
        "sample_count": int(n),
        "mean_reward_per_board": round(float(np.mean(rewards)) if n else 0.0, 3),
        "total_cost_per_1000_boards": round(float(-np.mean(rewards) * 1000.0) if n else 0.0, 1),
        "auto_pass_rate": round(float(np.sum(actions == ACTION_AUTO_PASS)) / max(n, 1), 4),
        "auto_fail_rate": round(float(np.sum(actions == ACTION_AUTO_FAIL)) / max(n, 1), 4),
        "human_escalation_rate": round(escalated / max(n, 1), 4),
        "escaped_fn_count": escaped_fn,
        "escaped_fn_rate": round(escaped_fn / max(total_defects, 1), 4),
        "false_auto_fail_count": false_auto_fail,
        "false_auto_fail_rate": round(false_auto_fail / max(total_normals, 1), 4),
    }


def bayes_optimal_triage_actions(
    p_defect: np.ndarray,
    is_critical_prob: np.ndarray | None = None,
    cost_matrix: TriageCostMatrix | None = None,
) -> np.ndarray:
    """Analytical cost-minimizing Bayes baseline for fair comparison against RL."""
    cm = cost_matrix or TriageCostMatrix()
    crit_p = is_critical_prob if is_critical_prob is not None else np.zeros_like(p_defect)
    out = np.zeros(len(p_defect), dtype=np.int64)
    for i, pd in enumerate(p_defect):
        p_d = float(np.clip(pd, 0.0, 1.0))
        eff_fn = cm.fn_cost * (1.0 + (cm.critical_fn_multiplier - 1.0) * float(np.clip(crit_p[i], 0.0, 1.0)))
        r_pass = p_d * eff_fn + (1.0 - p_d) * cm.correct_cost
        r_fail = p_d * cm.correct_cost + (1.0 - p_d) * cm.fp_cost
        r_rev = cm.review_cost
        out[i] = int(np.argmax([r_pass, r_fail, r_rev]))
    return out
