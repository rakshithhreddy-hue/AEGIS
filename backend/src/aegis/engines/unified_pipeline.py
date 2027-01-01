"""Authoritative Shared Supervised Inspection Pipeline (AEGIS V6.1).

Used identically by BOTH:
1. Live FastAPI upload-to-result inspection (`services/inspection.py`)
2. Offline benchmark & parity verification scripts/tests

Guarantees identical checkpoint selection, SHA-256 verification, preprocessing,
markup exclusion, composite collage gating, pin inspection, Stage 1 FPN localisation,
Stage 2 ROI classification, duplicate-region IoU suppression, 5-tier evidence
classification, Stage 3 Bayes cost-optimal triage, and visual artifact rendering.
"""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from aegis.core.config import Settings
from aegis.engines.defect_classifier import (
    DEFECT_TAXONOMY,
    DefectPredictionOutput,
    SupervisedPCBDefectDetector,
    SupervisedPCBDefectDetectorV2,
    defect_classifier_cache,
)
from aegis.engines.pin_inspector import PinInspectionResult, inspect_header_pins
from aegis.engines.reliability import (
    CompositeImageAssessment,
    MarkupAssessment,
    build_markup_exclusion_mask,
    compute_burn_saliency_mask,
    detect_composite_collage,
    detect_markup_contamination,
)
from aegis.engines.rl_triage import (
    ACTION_AUTO_FAIL,
    ACTION_AUTO_PASS,
    TriageCostMatrix,
    bayes_optimal_triage_actions,
)
from aegis.engines.spatial import render_classified_defect_overlay

AUTHORITATIVE_PIPELINE_VERSION = "aegis_unified_v6_1"
DECISION_POLICY_NAME = "bayes_cost_optimal_triage_v1"

# Explicit 5-tier evidence separation (Part 6)
EVIDENCE_CONFIRMED_DEFECT = "confirmed_physical_defect"
EVIDENCE_SUSPECTED_DEFECT = "suspected_physical_defect"
EVIDENCE_UNCLASSIFIED_DEVIATION = "unclassified_feature_deviation"
EVIDENCE_NORMAL_VARIATION = "normal_manufacturing_variation"
EVIDENCE_ARTEFACT_COMPOSITE = "annotation_or_image_artefact"

_GIT_COMMIT_CACHE: str | None = None


def get_repo_git_commit(root: Path) -> str:
    global _GIT_COMMIT_CACHE
    if _GIT_COMMIT_CACHE is not None:
        return _GIT_COMMIT_CACHE
    try:
        _GIT_COMMIT_CACHE = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.SubprocessError):
        _GIT_COMMIT_CACHE = "unknown"
    return _GIT_COMMIT_CACHE


def _bbox_iou(a: dict[str, Any], b: dict[str, Any]) -> float:
    ax1, ay1 = int(a["x"]), int(a["y"])
    ax2, ay2 = ax1 + int(a["width"]), ay1 + int(a["height"])
    bx1, by1 = int(b["x"]), int(b["y"])
    bx2, by2 = bx1 + int(b["width"]), by1 + int(b["height"])
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(1, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(1, (bx2 - bx1) * (by2 - by1))
    return float(inter) / float(area_a + area_b - inter)


def deduplicate_regions_iou(
    regions: list[dict[str, Any]], iou_threshold: float = 0.55
) -> tuple[list[dict[str, Any]], int]:
    """Suppress redundant overlapping boxes while preserving distinct small defects."""
    if len(regions) <= 1:
        return regions, 0
    ordered = sorted(
        regions,
        key=lambda r: (float(r.get("detection_confidence", 0.0)), float(r.get("classification_confidence", 0.0))),
        reverse=True,
    )
    kept: list[dict[str, Any]] = []
    suppressed = 0
    for cand in ordered:
        if any(_bbox_iou(cand, prev) >= iou_threshold for prev in kept):
            suppressed += 1
            continue
        kept.append(cand)
    for idx, r in enumerate(kept, start=1):
        r["region_id"] = idx
        r["region_code"] = f"D{idx:02d}"
    return kept, suppressed


def _classify_evidence_tier(region: dict[str, Any], det_thr: float) -> str:
    cat = str(region.get("category_key", "unclassified"))
    det_c = float(region.get("detection_confidence", 0.0))
    cls_c = float(region.get("classification_confidence", 0.0))
    if cat == "normal":
        return EVIDENCE_NORMAL_VARIATION
    if cat == "unclassified":
        return EVIDENCE_UNCLASSIFIED_DEVIATION
    if det_c >= max(0.70, det_thr + 0.15) and cls_c >= 0.65:
        return EVIDENCE_CONFIRMED_DEFECT
    return EVIDENCE_SUSPECTED_DEFECT


def _render_heatmap_rgb(prob_map: np.ndarray) -> np.ndarray:
    u8 = np.clip(prob_map * 255.0, 0, 255).astype(np.uint8)
    bgr = cv2.applyColorMap(u8, cv2.COLORMAP_INFERNO)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _render_overlay_rgb(
    original_rgb: np.ndarray, heatmap_rgb: np.ndarray, opacity: float
) -> np.ndarray:
    alpha = float(np.clip(opacity, 0.0, 1.0))
    return cv2.addWeighted(original_rgb, 1.0 - alpha, heatmap_rgb, alpha, 0.0)


@dataclass(frozen=True)
class UnifiedInspectionConfig:
    model_version: str | None = None
    overlay_opacity: float = 0.45
    dedup_iou_threshold: float = 0.55
    apply_thermal_saliency_override: bool = False  # Transparently recorded; disabled by default for parity


@dataclass
class UnifiedInspectionResult:
    pipeline_version: str
    model_version: str
    checkpoint_path: str
    checkpoint_sha256: str
    git_commit: str
    image_sha256: str
    calibration: dict[str, Any]
    decision_policy: str
    triage_action: str
    verdict: str
    reliability_state: str
    anomaly_detected: bool
    image_defect_probability: float
    defect_prob_threshold: float
    primary_category_key: str
    primary_category_label: str
    affected_area_pct: float
    defective_mask_pixels: int
    valid_inspection_pixels: int
    suppressed_duplicate_regions: int
    regions: list[dict[str, Any]]
    evidence_counts: dict[str, int]
    inference_ms: float
    markup: MarkupAssessment
    composite: CompositeImageAssessment
    pin_result: PinInspectionResult | None
    binary_mask_full: np.ndarray
    defect_prob_map_full: np.ndarray
    heatmap_rgb: np.ndarray
    overlay_rgb: np.ndarray
    marked_rgb: np.ndarray
    raw_prediction: DefectPredictionOutput

    def provenance_dict(self) -> dict[str, Any]:
        return {
            "pipeline_version": self.pipeline_version,
            "model_version": self.model_version,
            "checkpoint_path": self.checkpoint_path,
            "checkpoint_sha256": self.checkpoint_sha256,
            "git_commit": self.git_commit,
            "image_sha256": self.image_sha256,
            "calibration": self.calibration,
            "decision_policy": self.decision_policy,
            "triage_action": self.triage_action,
            "suppressed_duplicate_regions": self.suppressed_duplicate_regions,
            "evidence_counts": self.evidence_counts,
        }


def run_authoritative_supervised_inspection(
    rgb_array: np.ndarray,
    settings: Settings,
    *,
    raw_bytes: bytes | None = None,
    config: UnifiedInspectionConfig | None = None,
    detector_override: SupervisedPCBDefectDetector | SupervisedPCBDefectDetectorV2 | None = None,
) -> UnifiedInspectionResult | None:
    """Execute the single authoritative supervised inspection pipeline.

    Returns `None` only when no supervised checkpoint is available on disk
    (so isolated unit tests without checkpoints can fall back cleanly).
    """
    cfg = config or UnifiedInspectionConfig()
    det = detector_override or defect_classifier_cache.get(settings, model_version=cfg.model_version)
    if det is None:
        return None

    img_sha = (
        hashlib.sha256(raw_bytes).hexdigest()
        if raw_bytes is not None
        else hashlib.sha256(rgb_array.tobytes()).hexdigest()
    )
    markup = detect_markup_contamination(rgb_array)
    exclude_mask = build_markup_exclusion_mask(rgb_array, markup)
    composite = detect_composite_collage(rgb_array)
    pin_result = None if composite.is_composite else inspect_header_pins(rgb_array)
    burn_saliency = compute_burn_saliency_mask(rgb_array)

    pred = det.predict(rgb_array, exclude_mask=exclude_mask)
    raw_regs = [r.to_dict() for r in pred.regions]

    # Annotate thermal-saliency agreement/disagreement transparently
    for rr in raw_regs:
        raw_cat = rr["category_key"]
        raw_label = rr["defect_category"]
        raw_conf = rr["classification_confidence"]
        x0, y0 = max(0, rr["x"]), max(0, rr["y"])
        x1 = min(rgb_array.shape[1], x0 + rr["width"])
        y1 = min(rgb_array.shape[0], y0 + rr["height"])
        sal_frac = (
            float(burn_saliency[y0:y1, x0:x1].mean())
            if (burn_saliency is not None and x1 > x0 and y1 > y0)
            else 0.0
        )
        rr["raw_roi_top_category"] = raw_cat
        rr["raw_roi_top_label"] = raw_label
        rr["raw_roi_top_confidence"] = raw_conf
        rr["thermal_saliency_fraction"] = round(sal_frac, 4)
        rr["override_applied"] = False
        rr["override_reason"] = ""
        rr["model_disagreement"] = False
        if sal_frac >= 0.08 and raw_cat != "burn":
            rr["model_disagreement"] = True
            rr["override_reason"] = (
                f"Thermal-saliency evidence covers {sal_frac * 100:.1f}% of region while ROI "
                f"classifier predicted '{raw_label}' ({raw_conf * 100:.1f}%)."
            )
            if cfg.apply_thermal_saliency_override:
                btax = DEFECT_TAXONOMY["burn"]
                rr["override_applied"] = True
                rr["category_key"] = "burn"
                rr["defect_category"] = btax["display_name"]
                rr["short_label"] = btax["short_label"]
                rr["color_hex"] = btax["color_hex"]
                rr["color_rgb"] = list(btax["color_rgb"])
                rr["severity"] = btax["severity"]
                rr["physical_cues"] = list(btax["physical_cues"])
                rr["implications"] = str(btax["implications"])
                rr["recommended_actions"] = list(btax["recommended_actions"])

    regs, suppressed = deduplicate_regions_iou(raw_regs, iou_threshold=cfg.dedup_iou_threshold)

    evidence_counts: dict[str, int] = {
        EVIDENCE_CONFIRMED_DEFECT: 0,
        EVIDENCE_SUSPECTED_DEFECT: 0,
        EVIDENCE_UNCLASSIFIED_DEVIATION: 0,
        EVIDENCE_NORMAL_VARIATION: 0,
        EVIDENCE_ARTEFACT_COMPOSITE: 0,
    }
    for rr in regs:
        tier = _classify_evidence_tier(rr, pred.defect_prob_threshold)
        rr["evidence_tier"] = tier
        # Populate API schema parity fields so InspectionOut & CSV exports validate cleanly
        rr.setdefault("relative_area", round(float(rr.get("affected_area_pct", 0.0)) / 100.0, 6))
        rr.setdefault("peak_score", round(float(rr.get("detection_confidence", 0.0)), 4))
        rr.setdefault("mean_score", round(float(rr.get("classification_confidence", 0.0)), 4))
        evidence_counts[tier] = evidence_counts.get(tier, 0) + 1
    if markup.markup_detected or composite.is_composite:
        evidence_counts[EVIDENCE_ARTEFACT_COMPOSITE] += 1

    # Stage 3 Bayes cost-optimal triage action (matches V6 report policy)
    cm = TriageCostMatrix(fn_cost=-100.0, fp_cost=-25.0, review_cost=-5.0, critical_fn_multiplier=1.5)
    p_def = float(pred.image_defect_probability)
    primary_key = regs[0]["category_key"] if regs else pred.primary_category_key
    primary_label = regs[0]["defect_category"] if regs else pred.primary_category_label
    p_crit = p_def if primary_key in ("burn", "solder_bridge", "physical_damage") else 0.0
    triage_code = int(bayes_optimal_triage_actions(np.array([p_def]), np.array([p_crit]), cost_matrix=cm)[0])

    if composite.is_composite:
        triage_action = "REVIEW_REQUIRED"
        verdict = "REVIEW_REQUIRED"
        reliability_state = "uncertain"
        primary_key = "composite_collage"
        primary_label = composite.status_label
    elif markup.markup_detected or any(r.get("model_disagreement") for r in regs):
        triage_action = "REVIEW_REQUIRED"
        verdict = "REVIEW_REQUIRED"
        reliability_state = "uncertain"
    elif triage_code == ACTION_AUTO_FAIL and evidence_counts[EVIDENCE_CONFIRMED_DEFECT] > 0:
        triage_action = "AUTO_FAIL"
        verdict = "FAIL"
        reliability_state = "anomalous"
    elif triage_code == ACTION_AUTO_PASS and not pred.anomaly_detected and not (pin_result and pin_result.defects_found > 0):
        triage_action = "AUTO_PASS"
        verdict = "PASS"
        reliability_state = "normal"
    else:
        triage_action = "REVIEW_REQUIRED"
        verdict = "REVIEW_REQUIRED"
        reliability_state = "uncertain"

    # Build authoritative visual artifacts strictly from the SAME prediction output
    heatmap_rgb = _render_heatmap_rgb(pred.defect_prob_map_full)
    overlay_rgb = _render_overlay_rgb(rgb_array, heatmap_rgb, cfg.overlay_opacity)
    marked_rgb = render_classified_defect_overlay(
        original_rgb=rgb_array,
        binary_mask_full=pred.binary_mask_full,
        classified_regions=regs,
        excluded_markup_regions=markup.markup_regions,
    )

    ckpt_path_str = ""
    if hasattr(det, "checkpoint_path"):
        try:
            ckpt_path_str = det.checkpoint_path.relative_to(settings.root).as_posix()
        except ValueError:
            ckpt_path_str = str(det.checkpoint_path)

    calibration = {
        "seg_temperature": round(float(getattr(det, "seg_temperature", 1.0)), 4),
        "roi_temperature": round(float(getattr(det, "roi_temperature", getattr(det, "temperature", 1.0))), 4),
        "defect_prob_threshold": round(float(pred.defect_prob_threshold), 4),
        "normal_veto_threshold": round(float(getattr(det, "normal_veto_threshold", 0.65)), 4),
        "class_conf_threshold": round(float(pred.class_conf_threshold), 4),
        "score_is_calibrated": True,
        "calibration_method": "val_nll_temperature_scaling",
    }

    return UnifiedInspectionResult(
        pipeline_version=AUTHORITATIVE_PIPELINE_VERSION,
        model_version=pred.model_version,
        checkpoint_path=ckpt_path_str,
        checkpoint_sha256=str(getattr(det, "checkpoint_sha256", "")),
        git_commit=get_repo_git_commit(settings.root),
        image_sha256=img_sha,
        calibration=calibration,
        decision_policy=DECISION_POLICY_NAME,
        triage_action=triage_action,
        verdict=verdict,
        reliability_state=reliability_state,
        anomaly_detected=bool(pred.anomaly_detected),
        image_defect_probability=round(float(pred.image_defect_probability), 4),
        defect_prob_threshold=round(float(pred.defect_prob_threshold), 4),
        primary_category_key=primary_key,
        primary_category_label=primary_label,
        affected_area_pct=round(float(pred.affected_area_pct), 4),
        defective_mask_pixels=int(pred.defective_mask_pixels),
        valid_inspection_pixels=int(pred.valid_inspection_pixels),
        suppressed_duplicate_regions=suppressed,
        regions=regs,
        evidence_counts=evidence_counts,
        inference_ms=round(float(pred.inference_ms), 2),
        markup=markup,
        composite=composite,
        pin_result=pin_result,
        binary_mask_full=pred.binary_mask_full,
        defect_prob_map_full=pred.defect_prob_map_full,
        heatmap_rgb=heatmap_rgb,
        overlay_rgb=overlay_rgb,
        marked_rgb=marked_rgb,
        raw_prediction=pred,
    )
