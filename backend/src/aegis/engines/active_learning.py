"""Human-Reviewed Active Learning Engine for AEGIS PCB Defect Inspection.

Safety invariant:
    Model predictions are NEVER promoted to ground truth automatically.
    Every queued sample requires explicit human verification (`review_status="approved"`,
    non-empty `reviewer`, verified label, and optional bounding box) before export to a
    candidate training manifest.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aegis.core.paths import ensure_within_root


@dataclass(frozen=True)
class AcquisitionCandidate:
    sample_id: str
    rel_path: str
    sha256: str
    source: str
    predicted_label: str
    predicted_confidence: float
    runner_up_label: str
    runner_up_confidence: float
    margin: float
    entropy: float
    model_disagreement: bool
    ood_detected: bool
    acquisition_score: float
    reason: str
    review_status: str = "pending_human_review"  # pending_human_review | approved | rejected
    reviewer: str = ""
    verified_label: str = ""
    verified_bbox: list[int] | None = None
    review_notes: str = ""
    reviewed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_uncertainty_scores(probs: list[float]) -> tuple[float, float, float]:
    """Return (top_conf, top1_top2_margin, normalized_entropy) for a probability vector."""
    if not probs:
        return 0.0, 0.0, 1.0
    total = sum(max(0.0, float(p)) for p in probs)
    if total <= 0.0:
        return 0.0, 0.0, 1.0
    norm = [max(0.0, float(p)) / total for p in probs]
    sorted_p = sorted(norm, reverse=True)
    top1 = sorted_p[0]
    top2 = sorted_p[1] if len(sorted_p) > 1 else 0.0
    margin = max(0.0, top1 - top2)
    raw_h = -sum(p * math.log(p) for p in norm if p > 1e-12)
    max_h = math.log(len(norm)) if len(norm) > 1 else 1.0
    norm_h = min(1.0, max(0.0, raw_h / max(max_h, 1e-12)))
    return round(top1, 4), round(margin, 4), round(norm_h, 4)


def score_acquisition(
    probs: list[float],
    *,
    model_disagreement: bool = False,
    ood_detected: bool = False,
    is_confirmed_error: bool = False,
    rare_class_hint: bool = False,
) -> tuple[float, str]:
    """Compute human-review acquisition priority in [0, 1] with an explicit reason string."""
    top1, margin, entropy = compute_uncertainty_scores(probs)
    # Weighted acquisition signal: entropy + small margin + disagreement/OOD/confirmed error/rare class
    score = 0.40 * entropy + 0.35 * (1.0 - margin)
    reasons: list[str] = []
    if entropy >= 0.45:
        reasons.append(f"high_entropy={entropy:.2f}")
    if margin <= 0.25:
        reasons.append(f"low_margin={margin:.2f}")
    if model_disagreement:
        score += 0.25
        reasons.append("model_or_saliency_disagreement")
    if ood_detected:
        score += 0.20
        reasons.append("ood_domain_shift")
    if is_confirmed_error:
        score += 0.30
        reasons.append("verified_fp_or_fn")
    if rare_class_hint:
        score += 0.15
        reasons.append("underrepresented_class")
    if not reasons:
        reasons.append(f"routine_uncertainty(conf={top1:.2f})")
    return round(min(1.0, max(0.0, score)), 4), "; ".join(reasons)


def select_informative_candidates(
    candidates: list[AcquisitionCandidate],
    *,
    budget: int = 20,
    min_score: float = 0.25,
) -> list[AcquisitionCandidate]:
    """Select up to `budget` highest-priority unique samples for human review."""
    seen_sha: set[str] = set()
    ordered = sorted(candidates, key=lambda c: c.acquisition_score, reverse=True)
    selected: list[AcquisitionCandidate] = []
    for c in ordered:
        if c.acquisition_score < min_score:
            continue
        if c.sha256 in seen_sha:
            continue
        seen_sha.add(c.sha256)
        selected.append(c)
        if len(selected) >= max(1, budget):
            break
    return selected


def approve_candidate(
    candidate: AcquisitionCandidate,
    *,
    reviewer: str,
    verified_label: str,
    verified_bbox: list[int] | None = None,
    notes: str = "",
) -> AcquisitionCandidate:
    """Apply explicit human approval; refuses blank reviewer or blank label."""
    rev = reviewer.strip()
    lbl = verified_label.strip()
    if not rev:
        raise ValueError("Human reviewer identity is required to approve an active-learning sample.")
    if not lbl:
        raise ValueError("Verified physical defect label is required; model predictions cannot auto-label.")
    if verified_bbox is not None and (len(verified_bbox) != 4 or any(v < 0 for v in verified_bbox)):
        raise ValueError("verified_bbox must be [x, y, w, h] with non-negative integers.")
    data = candidate.to_dict()
    data.update(
        review_status="approved",
        reviewer=rev,
        verified_label=lbl,
        verified_bbox=list(verified_bbox) if verified_bbox is not None else None,
        review_notes=notes.strip(),
        reviewed_at=datetime.now(UTC).isoformat(),
    )
    return AcquisitionCandidate(**data)


@dataclass
class ActiveLearningQueue:
    queue_version: str = "aegis_active_learning_v1"
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    items: list[AcquisitionCandidate] = field(default_factory=list)

    def save(self, path: Path, root: Path) -> Path:
        safe = ensure_within_root(path, root=root)
        safe.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "queue_version": self.queue_version,
            "created_at": self.created_at,
            "total_items": len(self.items),
            "pending_count": sum(1 for x in self.items if x.review_status == "pending_human_review"),
            "approved_count": sum(1 for x in self.items if x.review_status == "approved"),
            "rejected_count": sum(1 for x in self.items if x.review_status == "rejected"),
            "auto_labeling_allowed": False,
            "items": [x.to_dict() for x in self.items],
        }
        safe.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return safe

    def export_approved_for_training(self, path: Path, root: Path, *, forbidden_hashes: set[str] | None = None) -> dict[str, Any]:
        """Export strictly human-approved items while enforcing zero challenge-set leakage."""
        safe = ensure_within_root(path, root=root)
        safe.parent.mkdir(parents=True, exist_ok=True)
        forbidden = forbidden_hashes or set()
        approved = []
        blocked_leakage = 0
        for item in self.items:
            if item.review_status != "approved" or not item.reviewer or not item.verified_label:
                continue
            if item.sha256 in forbidden:
                blocked_leakage += 1
                continue
            approved.append(item.to_dict())
        out = {
            "exported_at": datetime.now(UTC).isoformat(),
            "queue_version": self.queue_version,
            "approved_exported_count": len(approved),
            "blocked_external_challenge_leakage": blocked_leakage,
            "records": approved,
        }
        safe.write_text(json.dumps(out, indent=2), encoding="utf-8")
        return out
