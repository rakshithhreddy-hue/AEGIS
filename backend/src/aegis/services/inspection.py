"""End-to-end static-image inspection orchestration service."""

from __future__ import annotations

import json
import time
from typing import Any

from PIL import Image
from sqlalchemy.orm import Session

from aegis.core.config import Settings
from aegis.core.paths import ensure_within_root
from aegis.db.models import InspectionRecord, ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import ingest_image
from aegis.engines.novelty import (
    LightweightNoveltyDetector,
    NoveltyCalibrationRecord,
    check_novelty_calibration_compatibility,
    evaluate_novelty_warning,
)
from aegis.engines.pin_inspector import inspect_header_pins
from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image
from aegis.engines.quality import QualityConfig, assess_image_quality
from aegis.engines.reliability import (
    assess_domain_shift,
    build_inspection_justification,
    build_markup_exclusion_mask,
    compute_burn_saliency_mask,
    detect_composite_collage,
    detect_markup_contamination,
)
from aegis.engines.spatial import (
    generate_spatial_evidence,
    render_marked_inspection_image,
)
from aegis.engines.unified_pipeline import (
    UnifiedInspectionConfig,
    run_authoritative_supervised_inspection,
)
from aegis.services.audit import record_audit_event
from aegis.services.models import model_cache


def _save_png(arr, path) -> None:
    Image.fromarray(arr).save(path, format="PNG")


def run_inspection(
    db: Session,
    settings: Settings,
    raw_bytes: bytes,
    filename: str,
    model_id: str | None = None,
    overlay_opacity: float = 0.45,
    block_on_quality_fail: bool = True,
    threshold_override: float | None = None,
    product_category: str = "",
    novelty_detector: LightweightNoveltyDetector | None = None,
    novelty_calibration: NoveltyCalibrationRecord | None = None,
) -> InspectionRecord:
    """Execute ingestion -> quality gate -> preprocessing -> features -> anomaly -> spatial evidence."""
    ingested = ingest_image(raw_bytes, filename, settings)

    existing = (
        db.query(InspectionRecord.id)
        .filter(InspectionRecord.image_hash == ingested.image_hash)
        .first()
    )
    is_duplicate = existing is not None

    q_cfg = QualityConfig(block_on_fail=block_on_quality_fail)
    quality = assess_image_quality(ingested.rgb_array, q_cfg)

    record = InspectionRecord(
        id=ingested.inspection_id,
        model_id=model_id,
        original_filename=ingested.original_filename,
        stored_filename=ingested.stored_filename,
        image_hash=ingested.image_hash,
        is_duplicate=is_duplicate,
        content_type=ingested.content_type,
        width=ingested.width,
        height=ingested.height,
        file_size_bytes=ingested.file_size_bytes,
        quality_passed=quality.passed,
        quality_json=json.dumps(quality.to_dict()),
        original_rel_path=ingested.rel_path,
    )

    provenance: dict[str, Any] = {
        "image_format": ingested.image_format,
        "exif_transposed": ingested.exif_transposed,
        "mode": ingested.mode,
    }

    # Case 1: Quality-only mode (no model selected)
    if not model_id:
        record.status = "quality_only"
        record.reliability_state = "normal" if quality.passed and not quality.warnings else (
            "unusable_image" if not quality.passed else "uncertain"
        )
        record.review_required = not quality.passed or bool(quality.warnings)
        record.provenance_json = json.dumps(provenance)
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    # Validate requested model exists and is ready before quality-gate abstention
    model_rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if model_rec is None:
        raise ValueError(f"Reference model '{model_id}' not found.")
    if model_rec.status != "ready" or not model_rec.artifact_path:
        raise AnomalyModelError(
            f"Model '{model_rec.name}' is not ready (status={model_rec.status})."
        )

    # Case 2: Quality gate abstention
    if not quality.passed and block_on_quality_fail:
        record.status = "abstained"
        record.reliability_state = "unusable_image"
        record.abstained = True
        record.abstention_reason = "; ".join(quality.rejection_reasons)
        record.review_required = True
        record.provenance_json = json.dumps(provenance)
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    # Case 3: Full anomaly inspection against a ready reference model
    detector = model_cache.get(model_rec, settings)
    model_cfg = json.loads(model_rec.config_json or "{}")
    grid_size = int(model_cfg.get("grid_size", detector.grid_size))
    extractor = get_feature_extractor(model_rec.feature_extractor, grid_size=grid_size)

    markup_assessment = detect_markup_contamination(ingested.rgb_array)
    markup_exclude = build_markup_exclusion_mask(ingested.rgb_array, markup_assessment)
    composite_assessment = detect_composite_collage(ingested.rgb_array)
    pin_result = (
        None
        if composite_assessment.is_composite
        else inspect_header_pins(ingested.rgb_array)
    )
    burn_saliency = compute_burn_saliency_mask(ingested.rgb_array)

    t0 = time.perf_counter()
    letterboxed, tf_meta = preprocess_image(ingested.rgb_array, target_size=model_rec.image_size)
    features = extractor.extract(letterboxed)
    used_threshold = (
        float(threshold_override) if threshold_override is not None else float(model_rec.threshold)
    )
    pred = detector.predict(features, threshold_override=used_threshold)
    full_res_map = inverse_map_score_map(pred.patch_score_map, tf_meta)
    spatial = generate_spatial_evidence(
        original_rgb=ingested.rgb_array,
        full_res_score_map=full_res_map,
        threshold=used_threshold,
        overlay_opacity=overlay_opacity,
        exclude_mask=markup_exclude,
        physical_burn_mask=burn_saliency,
    )
    inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    ood_assessment = assess_domain_shift(
        patch_score_map=pred.patch_score_map,
        tf_meta=tf_meta,
        threshold=used_threshold,
        spatial=spatial,
    )
    borderline = (0.85 * used_threshold) <= pred.image_score <= (1.15 * used_threshold)
    has_quality_concern = (not quality.passed) or bool(quality.warnings)

    justification = build_inspection_justification(
        original_rgb=ingested.rgb_array,
        regions=spatial.regions,
        anomaly_detected=bool(pred.anomaly_detected),
        image_score=float(pred.image_score),
        threshold=used_threshold,
        score_is_calibrated=bool(pred.score_is_calibrated),
        quality_passed=bool(quality.passed),
        quality_warnings=list(quality.warnings),
        ood=ood_assessment,
        markup=markup_assessment,
        spatial=spatial,
        borderline=borderline,
        composite=composite_assessment,
    )

    # Run the single authoritative supervised pipeline (V6.1) when checkpoint is available.
    unified = run_authoritative_supervised_inspection(
        ingested.rgb_array,
        settings,
        raw_bytes=raw_bytes,
        config=UnifiedInspectionConfig(overlay_opacity=overlay_opacity),
    )

    hm_path = ensure_within_root(
        settings.derived_dir / f"{record.id}_heatmap.png", root=settings.root
    )
    ov_path = ensure_within_root(
        settings.derived_dir / f"{record.id}_overlay.png", root=settings.root
    )
    mk_path = ensure_within_root(
        settings.derived_dir / f"{record.id}_mask.png", root=settings.root
    )
    mkd_path = ensure_within_root(
        settings.derived_dir / f"{record.id}_marked.png", root=settings.root
    )

    if unified is not None:
        # Authoritative path: live API & offline benchmarks emit IDENTICAL outputs.
        _save_png(unified.heatmap_rgb, hm_path)
        _save_png(unified.overlay_rgb, ov_path)
        _save_png(unified.binary_mask_full, mk_path)
        _save_png(unified.marked_rgb, mkd_path)

        # Keep legacy PatchCore strictly as supplementary uncalibrated reference telemetry.
        legacy_pc_info: dict[str, Any] = {
            "model_name": model_rec.name,
            "algorithm": model_rec.algorithm,
            "anomaly_score": round(float(pred.image_score), 4),
            "threshold_used": round(float(used_threshold), 4),
            "anomaly_detected": bool(pred.anomaly_detected),
            "score_is_calibrated": False,
            "region_count": len(spatial.regions),
            "anomalous_area_ratio": spatial.anomalous_area_ratio,
            "role": "supplementary_uncalibrated_reference_only",
        }

        v2_info: dict[str, Any] = {
            "model_version": unified.model_version,
            "checkpoint_sha256": unified.checkpoint_sha256,
            "image_defect_probability": unified.image_defect_probability,
            "defect_prob_threshold": unified.defect_prob_threshold,
            "anomaly_detected": unified.anomaly_detected,
            "primary_category_key": unified.primary_category_key,
            "primary_category_label": unified.primary_category_label,
            "affected_area_pct": unified.affected_area_pct,
            "defective_mask_pixels": unified.defective_mask_pixels,
            "valid_inspection_pixels": unified.valid_inspection_pixels,
            "inference_ms": unified.inference_ms,
            "suppressed_duplicate_regions": unified.suppressed_duplicate_regions,
            "evidence_counts": unified.evidence_counts,
            "regions": unified.regions,
        }

        justification["verdict"] = unified.verdict
        justification["score_calibration_status"] = "temperature_scaled_probability"
        justification["overall_defect_category"] = unified.primary_category_label
        justification["composite_check"] = unified.composite.to_dict()
        justification["markup_contamination"] = unified.markup.to_dict()
        justification["region_assessments"] = [
            {
                "region_id": r["region_id"],
                "region_code": r["region_code"],
                "category_key": r["category_key"],
                "defect_category": r["defect_category"],
                "short_label": r["short_label"],
                "evidence_tier": r.get("evidence_tier", "suspected_physical_defect"),
                "color_hex": r["color_hex"],
                "color_rgb": r["color_rgb"],
                "location": f"(x={r['x']}, y={r['y']}, w={r['width']}, h={r['height']})",
                "bbox": {"x": r["x"], "y": r["y"], "width": r["width"], "height": r["height"]},
                "area_px": r["area_px"],
                "area_pct": r["affected_area_pct"],
                "peak_score": r["detection_confidence"],
                "classification_confidence": r["classification_confidence"],
                "severity": r["severity"],
                "visual_cues": r["physical_cues"],
                "visual_evidence": r["visual_evidence"],
                "observation": r["visual_evidence"],
                "potential_consequence": r["implications"],
                "recommendation": "; ".join(r["recommended_actions"]),
                "raw_roi_top_category": r.get("raw_roi_top_category"),
                "raw_roi_top_label": r.get("raw_roi_top_label"),
                "raw_roi_top_confidence": r.get("raw_roi_top_confidence"),
                "thermal_saliency_fraction": r.get("thermal_saliency_fraction"),
                "override_applied": bool(r.get("override_applied", False)),
                "override_reason": str(r.get("override_reason", "")),
                "model_disagreement": bool(r.get("model_disagreement", False)),
            }
            for r in unified.regions
        ]
        justification["area_estimation"] = {
            "valid_inspection_pixels": unified.valid_inspection_pixels,
            "defective_mask_pixels": unified.defective_mask_pixels,
            "mask_dimensions": [ingested.height, ingested.width],
            "affected_area_pct": unified.affected_area_pct,
            "area_reliable": not unified.composite.is_composite,
            "segmentation_mode": f"fpn_512_{unified.model_version}",
        }
        if unified.pin_result is not None and unified.pin_result.defects_found > 0:
            justification["pin_inspection_findings"] = [f.to_dict() for f in unified.pin_result.findings]
        justification["summary"] = (
            f"Authoritative {unified.model_version} (SHA {unified.checkpoint_sha256[:12]}…) "
            f"evaluated {ingested.width}×{ingested.height} image: "
            f"P(defect)={unified.image_defect_probability:.4f} vs thr={unified.defect_prob_threshold:.4f}, "
            f"{len(unified.regions)} deduplicated region(s), affected area={unified.affected_area_pct:.2f}%, "
            f"decision policy={unified.decision_policy} ({unified.triage_action})."
        )

        effective_anomaly_detected = unified.anomaly_detected
        effective_score = unified.image_defect_probability
        effective_threshold = unified.defect_prob_threshold
        effective_calibrated = True
        effective_inference_ms = unified.inference_ms
        effective_regions = unified.regions
        effective_area_ratio = round(unified.affected_area_pct / 100.0, 6)
        effective_reliability_state = (
            "unusable_image" if not quality.passed else unified.reliability_state
        )
        authoritative_prov = unified.provenance_dict()
        provenance["legacy_patchcore"] = legacy_pc_info
        provenance["authoritative_pipeline"] = authoritative_prov
    else:
        # Clean-room fallback when no supervised checkpoint is present on disk.
        _save_png(spatial.heatmap_rgb, hm_path)
        _save_png(spatial.overlay_rgb, ov_path)
        _save_png(spatial.mask_gray, mk_path)
        v2_info = None
        if pin_result is not None and pin_result.defects_found > 0:
            justification["pin_inspection_findings"] = [f.to_dict() for f in pin_result.findings]
            if justification["verdict"] == "PASS":
                justification["verdict"] = "REVIEW_REQUIRED"
                justification["overall_defect_category"] = "REVIEW REQUIRED — EXPERIMENTAL PIN DEFECT CANDIDATE"
                justification["review_reasons"].append(
                    f"Experimental native-resolution pin inspector flagged {pin_result.defects_found} header-pin defect candidate(s)."
                )
        if composite_assessment.is_composite:
            justification["verdict"] = "REVIEW_REQUIRED"
            justification["overall_defect_category"] = composite_assessment.status_label
        marked_rgb = render_marked_inspection_image(
            original_rgb=ingested.rgb_array,
            labels=spatial.region_masks_labels,
            regions=spatial.regions,
            region_label_ids=spatial.region_label_ids,
            region_assessments=justification["region_assessments"],
            excluded_markup_regions=markup_assessment.markup_regions,
        )
        _save_png(marked_rgb, mkd_path)
        effective_anomaly_detected = bool(pred.anomaly_detected)
        effective_score = round(float(pred.image_score), 4)
        effective_threshold = round(float(used_threshold), 4)
        effective_calibrated = bool(pred.score_is_calibrated)
        effective_inference_ms = inference_ms
        effective_regions = [r.to_dict() for r in spatial.regions]
        effective_area_ratio = spatial.anomalous_area_ratio
        if not quality.passed:
            effective_reliability_state = "unusable_image"
        elif ood_assessment.ood_detected or justification["verdict"] == "REVIEW_REQUIRED":
            effective_reliability_state = "uncertain"
        elif pred.anomaly_detected:
            effective_reliability_state = "anomalous"
        else:
            effective_reliability_state = "normal"

    reliability_state = effective_reliability_state

    # Optional complementary experimental novelty warning (reuses extracted `features`).
    # NEVER alters `pred.anomaly_detected` or `pred.image_score`.
    novelty_info: dict[str, Any] = {
        "novelty_status": "unavailable",
        "novelty_score": None,
        "novelty_threshold": None,
        "novelty_calibration_id": "",
        "novelty_calibration_scope": {},
        "novelty_experimental": True,
        "novelty_warning_reason": "missing_calibration",
        "primary_novelty_disagreement": False,
        "human_review_recommended": False,
    }
    effective_category = product_category or str(model_cfg.get("product_category", ""))
    if novelty_calibration is not None and novelty_detector is not None:
        compat_ok, compat_reason = check_novelty_calibration_compatibility(
            novelty_calibration,
            model_id=model_rec.id,
            feature_extractor=model_rec.feature_extractor,
            detector_algorithm=model_rec.algorithm,
            image_size=model_rec.image_size,
            grid_size=grid_size,
            preprocessing_version=tf_meta.version,
            product_category=effective_category,
        )
        if not compat_ok:
            novelty_info["novelty_warning_reason"] = compat_reason
            novelty_info["novelty_calibration_id"] = novelty_calibration.calibration_id
            novelty_info["novelty_calibration_scope"] = novelty_calibration.scope_dict()
        else:
            try:
                nr = novelty_detector.score(features)
                novelty_info = evaluate_novelty_warning(
                    primary_anomalous=bool(pred.anomaly_detected),
                    novelty_ratio=float(nr.novelty_ratio),
                    calibration=novelty_calibration,
                )
            except (ValueError, RuntimeError, TypeError, ArithmeticError) as exc:
                novelty_info.update(
                    {
                        "novelty_status": "error",
                        "novelty_calibration_id": novelty_calibration.calibration_id,
                        "novelty_calibration_scope": novelty_calibration.scope_dict(),
                        "novelty_warning_reason": f"novelty_error:{type(exc).__name__}:{str(exc)[:120]}",
                    }
                )
    elif novelty_calibration is not None:
        novelty_info["novelty_warning_reason"] = "novelty_detector_not_loaded"
        novelty_info["novelty_calibration_id"] = novelty_calibration.calibration_id
        novelty_info["novelty_calibration_scope"] = novelty_calibration.scope_dict()

    review_required = bool(
        justification["verdict"] in ("REVIEW_REQUIRED", "FAIL")
        or pred.anomaly_detected
        or borderline
        or has_quality_concern
        or novelty_info["human_review_recommended"]
    )

    provenance.update(
        {
            "model_id": model_rec.id,
            "model_name": model_rec.name,
            "algorithm": model_rec.algorithm,
            "feature_extractor": model_rec.feature_extractor,
            "extractor_device": getattr(extractor, "device", "cpu"),
            "image_size": model_rec.image_size,
            "grid_size": grid_size,
            "transform": tf_meta.to_dict(),
            "overlay_opacity": overlay_opacity,
            "borderline_score": borderline,
            "verdict": justification["verdict"],
            "justification": justification,
            "composite_check": composite_assessment.to_dict(),
            "pin_inspection": pin_result.to_dict() if pin_result is not None else None,
            "v2_defect_analysis": v2_info,
            "marked_rel_path": mkd_path.relative_to(settings.data_dir).as_posix(),
            "reliability_basis": (
                "out_of_domain_shift"
                if ood_assessment.ood_detected
                else (
                    "markup_contamination"
                    if markup_assessment.markup_detected
                    else (
                        "borderline_margin_15pct"
                        if borderline
                        else ("quality_warning" if has_quality_concern else "distance_vs_threshold")
                    )
                )
            ),
            "novelty_calibration_scope": novelty_info["novelty_calibration_scope"],
            "novelty_disclaimer": (
                "Experimental novelty score is a distance ratio relative to normal references, "
                "not a defect probability, confidence percentage, or universal OOD guarantee."
            ),
            "score_disclaimer": (
                "Anomaly score is an uncalibrated distance metric relative to the normal reference "
                "set, not a calibrated defect probability, confidence percentage, or proof of "
                "physical root cause."
            ),
        }
    )

    record.status = "completed"
    record.reliability_state = reliability_state
    record.abstained = False
    record.review_required = review_required
    record.anomaly_detected = effective_anomaly_detected
    record.anomaly_score = effective_score
    record.threshold_used = effective_threshold
    record.score_is_calibrated = effective_calibrated
    record.inference_ms = effective_inference_ms
    record.region_count = len(effective_regions)
    record.anomalous_area_ratio = effective_area_ratio
    record.regions_json = json.dumps(effective_regions)
    record.provenance_json = json.dumps(provenance)
    record.novelty_status = str(novelty_info["novelty_status"])
    record.novelty_score = novelty_info["novelty_score"]
    record.novelty_threshold = novelty_info["novelty_threshold"]
    record.novelty_calibration_id = str(novelty_info["novelty_calibration_id"])
    record.novelty_experimental = bool(novelty_info["novelty_experimental"])
    record.novelty_warning_reason = str(novelty_info["novelty_warning_reason"])
    record.primary_novelty_disagreement = bool(novelty_info["primary_novelty_disagreement"])
    record.human_review_recommended = bool(novelty_info["human_review_recommended"])
    record.heatmap_rel_path = hm_path.relative_to(settings.data_dir).as_posix()
    record.overlay_rel_path = ov_path.relative_to(settings.data_dir).as_posix()
    record.mask_rel_path = mk_path.relative_to(settings.data_dir).as_posix()

    report_path = ensure_within_root(
        settings.reports_dir / f"{record.id}.json", root=settings.root
    )
    report_payload = {
        "inspection_id": record.id,
        "original_filename": record.original_filename,
        "image_hash": record.image_hash,
        "quality": quality.to_dict(),
        "reliability_state": record.reliability_state,
        "anomaly_detected": record.anomaly_detected,
        "anomaly_score": record.anomaly_score,
        "threshold_used": record.threshold_used,
        "score_is_calibrated": record.score_is_calibrated,
        "review_required": record.review_required,
        "novelty_status": record.novelty_status,
        "novelty_score": record.novelty_score,
        "novelty_threshold": record.novelty_threshold,
        "novelty_calibration_id": record.novelty_calibration_id,
        "novelty_calibration_scope": novelty_info["novelty_calibration_scope"],
        "novelty_experimental": record.novelty_experimental,
        "novelty_warning_reason": record.novelty_warning_reason,
        "primary_novelty_disagreement": record.primary_novelty_disagreement,
        "human_review_recommended": record.human_review_recommended,
        "inference_ms": record.inference_ms,
        "verdict": justification["verdict"],
        "justification": justification,
        "regions": effective_regions,
        "anomalous_area_ratio": record.anomalous_area_ratio,
        "provenance": provenance,
    }
    report_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
    record.report_rel_path = report_path.relative_to(settings.data_dir).as_posix()

    db.add(record)
    db.flush()
    record_audit_event(
        db,
        event_type="inspection_completed",
        actor="SYSTEM",
        record_id=record.id,
        outcome=str(record.reliability_state),
        details={
            "model_id": model_rec.id,
            "image_hash": record.image_hash,
            "anomaly_detected": bool(record.anomaly_detected),
            "review_required": bool(record.review_required),
            "feature_extractor": model_rec.feature_extractor,
            "algorithm": model_rec.algorithm,
            "category": effective_category or None,
        },
    )
    db.commit()
    db.refresh(record)
    return record
