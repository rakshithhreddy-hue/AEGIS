"""FastAPI route handlers for AEGIS — Spatial Intelligence."""

from __future__ import annotations

import csv
import io
import json
import time
import zipfile
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from aegis import __version__
from aegis.core.config import get_settings
from aegis.core.hardware import probe_hardware
from aegis.core.paths import ensure_within_root
from aegis.db.models import (
    BatchItemRecord,
    BatchJobRecord,
    BenchmarkRunRecord,
    DatasetRecord,
    InspectionRecord,
    ReferenceModelRecord,
)
from aegis.db.session import get_db
from aegis.engines.anomaly import AnomalyModelError
from aegis.engines.datasets import build_dataset_manifest, save_manifest
from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold
from aegis.engines.features import get_feature_extractor, list_extractors
from aegis.engines.ingestion import IngestionError, decode_and_validate_image
from aegis.engines.preprocessing import preprocess_image
from aegis.schemas import (
    BatchItemOut,
    BatchJobOut,
    BenchmarkEvaluateIn,
    BenchmarkRunDatasetIn,
    BenchmarkRunOut,
    DatasetOut,
    DatasetRegisterIn,
    ExtractorInfoOut,
    InspectionOut,
    InspectionReviewIn,
    ModelCreateDraftIn,
    ModelOut,
    ThresholdUpdateIn,
)
from aegis.services.batch import create_and_run_batch, export_batch_csv, export_batch_json
from aegis.services.inspection import run_inspection
from aegis.services.models import (
    activate_model,
    create_draft_model,
    deactivate_model,
    fit_existing_model,
    model_cache,
    train_reference_model,
    verify_model_integrity,
)

router = APIRouter(prefix="/api/v1")


def _serialize_model(rec: ReferenceModelRecord) -> ModelOut:
    return ModelOut(
        id=rec.id,
        name=rec.name,
        description=rec.description,
        algorithm=rec.algorithm,
        feature_extractor=rec.feature_extractor,
        image_size=rec.image_size,
        status=rec.status,
        is_active=bool(rec.is_active),
        artifact_sha256=rec.artifact_sha256 or "",
        reference_count=rec.reference_count,
        threshold=rec.threshold,
        score_mean=rec.score_mean,
        score_std=rec.score_std,
        score_max=rec.score_max,
        score_is_calibrated=rec.score_is_calibrated,
        metrics=json.loads(rec.metrics_json or "{}"),
        config=json.loads(rec.config_json or "{}"),
        error_message=rec.error_message,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


def _artifact_url(rel_path: str, kind: str, inspection_id: str) -> str | None:
    return f"/api/v1/inspections/{inspection_id}/artifacts/{kind}" if rel_path else None


def _serialize_inspection(rec: InspectionRecord) -> InspectionOut:
    prov = json.loads(rec.provenance_json or "{}")
    return InspectionOut(
        id=rec.id,
        model_id=rec.model_id,
        original_filename=rec.original_filename,
        image_hash=rec.image_hash,
        is_duplicate=rec.is_duplicate,
        content_type=rec.content_type,
        width=rec.width,
        height=rec.height,
        file_size_bytes=rec.file_size_bytes,
        quality_passed=rec.quality_passed,
        quality=json.loads(rec.quality_json or "{}"),
        status=rec.status,
        reliability_state=rec.reliability_state or "normal",
        abstained=rec.abstained,
        abstention_reason=rec.abstention_reason,
        review_required=rec.review_required,
        human_decision=rec.human_decision or "",
        review_notes=rec.review_notes or "",
        anomaly_detected=rec.anomaly_detected,
        anomaly_score=rec.anomaly_score,
        threshold_used=rec.threshold_used,
        score_is_calibrated=rec.score_is_calibrated,
        inference_ms=rec.inference_ms,
        region_count=rec.region_count,
        anomalous_area_ratio=rec.anomalous_area_ratio,
        regions=json.loads(rec.regions_json or "[]"),
        provenance=prov,
        novelty_status=rec.novelty_status or "unavailable",
        novelty_score=rec.novelty_score,
        novelty_threshold=rec.novelty_threshold,
        novelty_calibration_id=rec.novelty_calibration_id or "",
        novelty_calibration_scope=prov.get("novelty_calibration_scope", {})
        if isinstance(prov, dict)
        else {},
        novelty_experimental=bool(rec.novelty_experimental)
        if rec.novelty_experimental is not None
        else True,
        novelty_warning_reason=rec.novelty_warning_reason or "",
        primary_novelty_disagreement=bool(rec.primary_novelty_disagreement),
        human_review_recommended=bool(rec.human_review_recommended),
        artifacts={
            "original": _artifact_url(rec.original_rel_path, "original", rec.id),
            "marked": _artifact_url(
                str(prov.get("marked_rel_path", "")) if isinstance(prov, dict) else "",
                "marked",
                rec.id,
            ),
            "heatmap": _artifact_url(rec.heatmap_rel_path, "heatmap", rec.id),
            "overlay": _artifact_url(rec.overlay_rel_path, "overlay", rec.id),
            "mask": _artifact_url(rec.mask_rel_path, "mask", rec.id),
            "report": _artifact_url(rec.report_rel_path, "report", rec.id),
        },
        created_at=rec.created_at,
    )


def _serialize_dataset(rec: DatasetRecord) -> DatasetOut:
    return DatasetOut(
        id=rec.id,
        name=rec.name,
        version=rec.version,
        license_name=rec.license_name,
        root_rel_path=rec.root_rel_path,
        manifest_rel_path=rec.manifest_rel_path,
        total_items=rec.total_items,
        duplicate_count=rec.duplicate_count,
        leakage_hash_count=rec.leakage_hash_count,
        created_at=rec.created_at,
    )


def _serialize_benchmark(rec: BenchmarkRunRecord) -> BenchmarkRunOut:
    return BenchmarkRunOut(
        id=rec.id,
        name=rec.name,
        model_id=rec.model_id,
        dataset_id=rec.dataset_id,
        threshold_used=rec.threshold_used,
        calibration_method=rec.calibration_method,
        auroc=rec.auroc,
        average_precision=rec.average_precision,
        precision=rec.precision,
        recall=rec.recall,
        f1=rec.f1,
        fpr=rec.fpr,
        fnr=rec.fnr,
        sample_count=rec.sample_count,
        mean_latency_ms=rec.mean_latency_ms,
        metrics=json.loads(rec.metrics_json or "{}"),
        created_at=rec.created_at,
    )


def _serialize_batch(job: BatchJobRecord, items: list[BatchItemRecord]) -> BatchJobOut:
    return BatchJobOut(
        id=job.id,
        name=job.name,
        model_id=job.model_id,
        status=job.status,
        total_items=job.total_items,
        processed_items=job.processed_items,
        succeeded_items=job.succeeded_items,
        failed_items=job.failed_items,
        anomaly_count=job.anomaly_count,
        cancel_requested=bool(job.cancel_requested),
        error_message=job.error_message or "",
        items=[
            BatchItemOut(
                id=it.id,
                batch_id=it.batch_id,
                filename=it.filename,
                inspection_id=it.inspection_id,
                status=it.status,
                reliability_state=it.reliability_state or "",
                anomaly_detected=it.anomaly_detected,
                anomaly_score=it.anomaly_score,
                error_message=it.error_message or "",
                created_at=it.created_at,
            )
            for it in items
        ],
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


# --- Health & System ---


def _resolve_default_model_id(db: Session) -> str | None:
    """Return the active ready model ID, falling back to the latest ready model."""
    active = (
        db.query(ReferenceModelRecord)
        .filter(ReferenceModelRecord.is_active.is_(True), ReferenceModelRecord.status == "ready")
        .order_by(ReferenceModelRecord.updated_at.desc())
        .first()
    )
    if active is not None:
        return active.id
    fallback = (
        db.query(ReferenceModelRecord)
        .filter(ReferenceModelRecord.status == "ready")
        .order_by(ReferenceModelRecord.updated_at.desc())
        .first()
    )
    return fallback.id if fallback is not None else None


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "AEGIS — Spatial Intelligence",
        "version": __version__,
        "scope": "static_images_only",
        "inspection_ready": _resolve_default_model_id(db) is not None,
        "models_count": db.query(ReferenceModelRecord).count(),
        "inspections_count": db.query(InspectionRecord).count(),
        "datasets_count": db.query(DatasetRecord).count(),
        "benchmarks_count": db.query(BenchmarkRunRecord).count(),
        "batches_count": db.query(BatchJobRecord).count(),
        "cache": model_cache.status(),
    }


@router.get("/system/hardware")
def get_hardware_info() -> dict[str, Any]:
    settings = get_settings()
    info = probe_hardware()
    info["aegis_root"] = str(settings.root)
    info["cache"] = model_cache.status()
    return info


@router.post("/system/unload-model")
def unload_cached_model() -> dict[str, str]:
    model_cache.invalidate()
    return {"status": "unloaded"}


# --- Feature Extractors & Model Lifecycle ---


@router.get("/models/extractors", response_model=list[ExtractorInfoOut])
def get_extractors() -> list[ExtractorInfoOut]:
    return [ExtractorInfoOut(**item) for item in list_extractors()]


@router.get("/models", response_model=list[ModelOut])
def list_models(db: Session = Depends(get_db)) -> list[ModelOut]:
    rows = db.query(ReferenceModelRecord).order_by(ReferenceModelRecord.created_at.desc()).all()
    return [_serialize_model(r) for r in rows]


@router.post("/models", response_model=ModelOut, status_code=status.HTTP_201_CREATED)
def register_draft_model(body: ModelCreateDraftIn, db: Session = Depends(get_db)) -> ModelOut:
    try:
        rec = create_draft_model(
            db=db,
            name=body.name,
            description=body.description,
            algorithm=body.algorithm,
            feature_extractor_name=body.feature_extractor,
            image_size=body.image_size,
            grid_size=body.grid_size,
        )
        return _serialize_model(rec)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/models/{model_id}", response_model=ModelOut)
def get_model(model_id: str, db: Session = Depends(get_db)) -> ModelOut:
    rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Reference model not found.")
    return _serialize_model(rec)


@router.post("/models/{model_id}/fit", response_model=ModelOut)
async def fit_model(
    model_id: str,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> ModelOut:
    settings = get_settings()
    rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Reference model not found.")
    payloads: list[tuple[str, bytes]] = []
    for f in files:
        payloads.append((f.filename or "ref.png", await f.read()))
    try:
        updated = fit_existing_model(db, settings, rec, payloads)
        return _serialize_model(updated)
    except (IngestionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (AnomalyModelError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/models/train", response_model=ModelOut, status_code=status.HTTP_201_CREATED)
async def train_model(
    name: str = Form(...),
    description: str = Form(""),
    algorithm: str = Form("padim_lite"),
    feature_extractor: str = Form("multiscale_texture_v1"),
    image_size: int = Form(256),
    grid_size: int = Form(16),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> ModelOut:
    settings = get_settings()
    if image_size < 64 or image_size > 512:
        raise HTTPException(status_code=400, detail="image_size must be between 64 and 512.")
    if grid_size < 4 or grid_size > 32:
        raise HTTPException(status_code=400, detail="grid_size must be between 4 and 32.")

    payloads: list[tuple[str, bytes]] = []
    for f in files:
        raw = await f.read()
        payloads.append((f.filename or "ref.png", raw))

    try:
        rec = train_reference_model(
            db=db,
            settings=settings,
            name=name,
            description=description,
            algorithm=algorithm,
            feature_extractor_name=feature_extractor,
            image_size=image_size,
            files=payloads,
            grid_size=grid_size,
        )
        return _serialize_model(rec)
    except (IngestionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (AnomalyModelError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/models/{model_id}/activate", response_model=ModelOut)
def activate_reference_model(model_id: str, db: Session = Depends(get_db)) -> ModelOut:
    try:
        rec = activate_model(db, model_id)
        return _serialize_model(rec)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AnomalyModelError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/models/{model_id}/deactivate", response_model=ModelOut)
def deactivate_reference_model(model_id: str, db: Session = Depends(get_db)) -> ModelOut:
    try:
        rec = deactivate_model(db, model_id)
        return _serialize_model(rec)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/models/{model_id}/verify")
def verify_reference_model_integrity(model_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    try:
        return verify_model_integrity(db, settings, model_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/models/{model_id}/threshold", response_model=ModelOut)
def update_model_threshold(
    model_id: str,
    body: ThresholdUpdateIn,
    db: Session = Depends(get_db),
) -> ModelOut:
    rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Reference model not found.")
    rec.threshold = float(body.threshold)
    rec.score_is_calibrated = False
    db.commit()
    db.refresh(rec)
    return _serialize_model(rec)


@router.delete("/models/{model_id}")
def delete_model(model_id: str, db: Session = Depends(get_db)) -> dict[str, str]:
    settings = get_settings()
    rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Reference model not found.")
    model_cache.invalidate(model_id)
    if rec.artifact_path:
        artifact = ensure_within_root(settings.data_dir / rec.artifact_path, root=settings.root)
        if artifact.exists():
            artifact.unlink()
    db.delete(rec)
    db.commit()
    return {"status": "deleted", "id": model_id}


# --- Inspection & Investigation Endpoints ---


@router.post("/inspections", response_model=InspectionOut, status_code=status.HTTP_201_CREATED)
async def create_inspection(
    file: UploadFile = File(...),
    model_id: str | None = Form(None),
    overlay_opacity: float = Form(0.45),
    block_on_quality_fail: bool = Form(True),
    threshold_override: float | None = Form(None),
    quality_only: bool = Form(False),
    db: Session = Depends(get_db),
) -> InspectionOut:
    settings = get_settings()
    raw = await file.read()
    effective_model_id = None if quality_only else (model_id or _resolve_default_model_id(db))
    try:
        rec = run_inspection(
            db=db,
            settings=settings,
            raw_bytes=raw,
            filename=file.filename or "image.png",
            model_id=effective_model_id,
            overlay_opacity=overlay_opacity,
            block_on_quality_fail=block_on_quality_fail,
            threshold_override=threshold_override,
        )
        return _serialize_inspection(rec)
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (AnomalyModelError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/inspections", response_model=list[InspectionOut])
def list_inspections(
    limit: int = Query(50, ge=1, le=200),
    reliability_state: str | None = Query(None),
    db: Session = Depends(get_db),
) -> list[InspectionOut]:
    q = db.query(InspectionRecord)
    if reliability_state:
        q = q.filter(InspectionRecord.reliability_state == reliability_state)
    rows = q.order_by(InspectionRecord.created_at.desc()).limit(limit).all()
    return [_serialize_inspection(r) for r in rows]


@router.get("/inspections/{inspection_id}", response_model=InspectionOut)
def get_inspection(inspection_id: str, db: Session = Depends(get_db)) -> InspectionOut:
    rec = db.query(InspectionRecord).filter(InspectionRecord.id == inspection_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    return _serialize_inspection(rec)


@router.patch("/inspections/{inspection_id}/review", response_model=InspectionOut)
def save_inspection_review(
    inspection_id: str,
    body: InspectionReviewIn,
    db: Session = Depends(get_db),
) -> InspectionOut:
    from aegis.services.audit import record_audit_event

    rec = db.query(InspectionRecord).filter(InspectionRecord.id == inspection_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    previous_decision = rec.human_decision or ""
    rec.human_decision = body.human_decision
    rec.review_notes = body.review_notes.strip()
    if body.human_decision in ("approved_normal", "confirmed_anomaly"):
        rec.review_required = False
    record_audit_event(
        db,
        event_type="inspection_reviewed",
        actor="LOCAL_UNAUTHENTICATED_OPERATOR",
        record_id=rec.id,
        outcome=str(body.human_decision),
        details={
            "previous_decision": previous_decision,
            "human_decision": body.human_decision,
            "original_anomaly_detected": rec.anomaly_detected,
        },
    )
    db.commit()
    db.refresh(rec)
    return _serialize_inspection(rec)


@router.get("/inspections/{inspection_id}/artifacts/{kind}")
def get_inspection_artifact(inspection_id: str, kind: str, db: Session = Depends(get_db)):
    settings = get_settings()
    rec = db.query(InspectionRecord).filter(InspectionRecord.id == inspection_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")

    prov = json.loads(rec.provenance_json or "{}")
    mapping = {
        "original": (rec.original_rel_path, rec.content_type),
        "marked": (
            str(prov.get("marked_rel_path", "")) if isinstance(prov, dict) else "",
            "image/png",
        ),
        "heatmap": (rec.heatmap_rel_path, "image/png"),
        "overlay": (rec.overlay_rel_path, "image/png"),
        "mask": (rec.mask_rel_path, "image/png"),
        "report": (rec.report_rel_path, "application/json"),
    }
    if kind not in mapping:
        raise HTTPException(status_code=400, detail=f"Unknown artifact kind '{kind}'.")

    rel_path, media_type = mapping[kind]
    if not rel_path:
        raise HTTPException(
            status_code=404, detail=f"Artifact '{kind}' not available for this inspection."
        )

    resolved = ensure_within_root(settings.data_dir / rel_path, root=settings.root)
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="Artifact file missing on disk.")
    return FileResponse(resolved, media_type=media_type, filename=resolved.name)


def _regions_csv(rec: InspectionRecord) -> str:
    regions = json.loads(rec.regions_json or "[]")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "inspection_id",
            "region_id",
            "x",
            "y",
            "width",
            "height",
            "area_px",
            "relative_area",
            "peak_score",
            "mean_score",
        ]
    )
    for r in regions:
        writer.writerow(
            [
                rec.id,
                r.get("region_id"),
                r.get("x"),
                r.get("y"),
                r.get("width"),
                r.get("height"),
                r.get("area_px"),
                r.get("relative_area"),
                r.get("peak_score"),
                r.get("mean_score"),
            ]
        )
    return buf.getvalue()


@router.get("/inspections/{inspection_id}/export/csv")
def export_inspection_regions_csv(inspection_id: str, db: Session = Depends(get_db)):
    rec = db.query(InspectionRecord).filter(InspectionRecord.id == inspection_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    return PlainTextResponse(
        content=_regions_csv(rec),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="inspection_{inspection_id}_regions.csv"'
        },
    )


@router.get("/inspections/{inspection_id}/export/bundle")
def export_inspection_bundle_zip(inspection_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    rec = db.query(InspectionRecord).filter(InspectionRecord.id == inspection_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        artifacts = [
            ("original", rec.original_rel_path),
            ("heatmap", rec.heatmap_rel_path),
            ("overlay", rec.overlay_rel_path),
            ("mask", rec.mask_rel_path),
            ("report", rec.report_rel_path),
        ]
        for label, rel_path in artifacts:
            if not rel_path:
                continue
            resolved = ensure_within_root(settings.data_dir / rel_path, root=settings.root)
            if resolved.exists():
                arcname = "report.json" if label == "report" else f"{label}{resolved.suffix}"
                zf.write(resolved, arcname=arcname)
        zf.writestr("regions.csv", _regions_csv(rec))

    zbuf.seek(0)
    return StreamingResponse(
        zbuf,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="aegis_evidence_{inspection_id}.zip"'
        },
    )


# --- Batch Inspection Endpoints ---


@router.post("/batches", response_model=BatchJobOut, status_code=status.HTTP_201_CREATED)
async def create_batch(
    name: str = Form("Batch Inspection"),
    model_id: str | None = Form(None),
    overlay_opacity: float = Form(0.45),
    block_on_quality_fail: bool = Form(True),
    run_sync: bool = Form(False),
    quality_only: bool = Form(False),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> BatchJobOut:
    settings = get_settings()
    effective_model_id = None if quality_only else (model_id or _resolve_default_model_id(db))
    if effective_model_id:
        model_rec = (
            db.query(ReferenceModelRecord)
            .filter(ReferenceModelRecord.id == effective_model_id)
            .first()
        )
        if model_rec is None:
            raise HTTPException(status_code=404, detail="Reference model not found.")
        if model_rec.status != "ready":
            raise HTTPException(
                status_code=409,
                detail=f"Model '{model_rec.name}' is not ready (status={model_rec.status}).",
            )

    payloads: list[tuple[str, bytes]] = []
    for f in files:
        payloads.append((f.filename or "upload.png", await f.read()))

    try:
        job = create_and_run_batch(
            db=db,
            settings=settings,
            name=name,
            payloads=payloads,
            model_id=effective_model_id,
            overlay_opacity=overlay_opacity,
            block_on_quality_fail=block_on_quality_fail,
            run_sync=run_sync,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    items = (
        db.query(BatchItemRecord)
        .filter(BatchItemRecord.batch_id == job.id)
        .order_by(BatchItemRecord.created_at.asc())
        .all()
    )
    return _serialize_batch(job, items)


@router.get("/batches", response_model=list[BatchJobOut])
def list_batches(db: Session = Depends(get_db)) -> list[BatchJobOut]:
    jobs = db.query(BatchJobRecord).order_by(BatchJobRecord.created_at.desc()).limit(50).all()
    out: list[BatchJobOut] = []
    for job in jobs:
        items = (
            db.query(BatchItemRecord)
            .filter(BatchItemRecord.batch_id == job.id)
            .order_by(BatchItemRecord.created_at.asc())
            .all()
        )
        out.append(_serialize_batch(job, items))
    return out


@router.get("/batches/{batch_id}", response_model=BatchJobOut)
def get_batch(batch_id: str, db: Session = Depends(get_db)) -> BatchJobOut:
    job = db.query(BatchJobRecord).filter(BatchJobRecord.id == batch_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    items = (
        db.query(BatchItemRecord)
        .filter(BatchItemRecord.batch_id == job.id)
        .order_by(BatchItemRecord.created_at.asc())
        .all()
    )
    return _serialize_batch(job, items)


@router.post("/batches/{batch_id}/cancel", response_model=BatchJobOut)
def cancel_batch(batch_id: str, db: Session = Depends(get_db)) -> BatchJobOut:
    job = db.query(BatchJobRecord).filter(BatchJobRecord.id == batch_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    job.cancel_requested = True
    if job.status == "pending":
        job.status = "cancelled"
    db.commit()
    db.refresh(job)
    items = (
        db.query(BatchItemRecord)
        .filter(BatchItemRecord.batch_id == job.id)
        .order_by(BatchItemRecord.created_at.asc())
        .all()
    )
    return _serialize_batch(job, items)


@router.get("/batches/{batch_id}/export/{fmt}")
def export_batch(batch_id: str, fmt: str, db: Session = Depends(get_db)):
    job = db.query(BatchJobRecord).filter(BatchJobRecord.id == batch_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Batch job not found.")
    items = (
        db.query(BatchItemRecord)
        .filter(BatchItemRecord.batch_id == job.id)
        .order_by(BatchItemRecord.created_at.asc())
        .all()
    )
    if fmt == "json":
        return PlainTextResponse(
            content=export_batch_json(job, items),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="batch_{batch_id}.json"'},
        )
    if fmt == "csv":
        return PlainTextResponse(
            content=export_batch_csv(items),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="batch_{batch_id}.csv"'},
        )
    raise HTTPException(status_code=400, detail="Unsupported export format. Use 'json' or 'csv'.")


# --- Dataset Laboratory Endpoints ---


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(db: Session = Depends(get_db)) -> list[DatasetOut]:
    rows = db.query(DatasetRecord).order_by(DatasetRecord.created_at.desc()).all()
    return [_serialize_dataset(r) for r in rows]


@router.post("/datasets/register", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
def register_dataset(body: DatasetRegisterIn, db: Session = Depends(get_db)) -> DatasetOut:
    settings = get_settings()
    try:
        datasets_root = ensure_within_root(settings.data_dir / "datasets", root=settings.root)
        ds_dir = ensure_within_root(datasets_root / body.rel_path, root=datasets_root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ds_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Dataset directory not found: {body.rel_path}")

    manifest = build_dataset_manifest(
        ds_dir,
        name=body.name,
        version=body.version,
        license_name=body.license_name,
        aegis_root=settings.root,
    )
    rec = DatasetRecord(
        name=body.name,
        version=body.version,
        license_name=body.license_name,
        root_rel_path=ds_dir.relative_to(settings.data_dir).as_posix(),
        total_items=len(manifest.items),
        duplicate_count=len(manifest.duplicates),
        leakage_hash_count=len(manifest.split_leakage),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)

    manifest_path = save_manifest(
        manifest,
        settings.reports_dir / f"dataset_{rec.id}_manifest.json",
        aegis_root=settings.root,
    )
    rec.manifest_rel_path = manifest_path.relative_to(settings.data_dir).as_posix()
    db.commit()
    db.refresh(rec)
    return _serialize_dataset(rec)


@router.get("/datasets/{dataset_id}/manifest")
def get_dataset_manifest(dataset_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    rec = db.query(DatasetRecord).filter(DatasetRecord.id == dataset_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    if not rec.manifest_rel_path:
        raise HTTPException(status_code=404, detail="Manifest not available.")
    path = ensure_within_root(settings.data_dir / rec.manifest_rel_path, root=settings.root)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Manifest file missing on disk.")
    return json.loads(path.read_text(encoding="utf-8"))


@router.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: str, db: Session = Depends(get_db)) -> dict[str, str]:
    settings = get_settings()
    rec = db.query(DatasetRecord).filter(DatasetRecord.id == dataset_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    if rec.manifest_rel_path:
        mp = ensure_within_root(settings.data_dir / rec.manifest_rel_path, root=settings.root)
        if mp.exists():
            mp.unlink()
    db.delete(rec)
    db.commit()
    return {"status": "deleted", "id": dataset_id}


# --- Benchmark Laboratory Endpoints ---


@router.get("/benchmarks", response_model=list[BenchmarkRunOut])
def list_benchmarks(db: Session = Depends(get_db)) -> list[BenchmarkRunOut]:
    rows = db.query(BenchmarkRunRecord).order_by(BenchmarkRunRecord.created_at.desc()).all()
    return [_serialize_benchmark(r) for r in rows]


@router.post("/benchmarks/evaluate", response_model=BenchmarkRunOut, status_code=status.HTTP_201_CREATED)
def run_benchmark_evaluation(
    body: BenchmarkEvaluateIn, db: Session = Depends(get_db)
) -> BenchmarkRunOut:
    if len(body.labels) != len(body.scores):
        raise HTTPException(status_code=400, detail="labels and scores must have the same length.")

    cal_info: dict[str, Any] = {}
    cal_method = "none"
    threshold = body.threshold

    if body.calibration_method:
        try:
            cal_info = select_validation_threshold(
                body.labels, body.scores, method=body.calibration_method
            )
            threshold = float(cal_info["threshold"])
            cal_method = cal_info["method"]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if threshold is None:
        raise HTTPException(
            status_code=400,
            detail="Provide either an explicit 'threshold' or a 'calibration_method' ('youden' or 'f1').",
        )

    try:
        ev = evaluate_predictions(
            labels=body.labels,
            scores=body.scores,
            threshold=threshold,
            latencies_ms=body.latencies_ms,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    payload = {
        **ev.to_dict(),
        "calibration": cal_info,
        "note": (
            "Threshold selection via Youden/F1 is NOT probability calibration. "
            "Scores remain distance metrics relative to the normal reference set."
        ),
    }
    rec = BenchmarkRunRecord(
        name=body.name,
        model_id=body.model_id,
        dataset_id=body.dataset_id,
        threshold_used=ev.threshold,
        calibration_method=cal_method,
        auroc=ev.auroc,
        average_precision=ev.average_precision,
        precision=ev.precision,
        recall=ev.recall,
        f1=ev.f1,
        fpr=ev.fpr,
        fnr=ev.fnr,
        sample_count=ev.sample_count,
        mean_latency_ms=ev.mean_latency_ms,
        metrics_json=json.dumps(payload),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _serialize_benchmark(rec)


@router.post(
    "/benchmarks/run-dataset",
    response_model=BenchmarkRunOut,
    status_code=status.HTTP_201_CREATED,
)
def run_benchmark_on_dataset(
    body: BenchmarkRunDatasetIn, db: Session = Depends(get_db)
) -> BenchmarkRunOut:
    """Execute genuine model inference over a registered dataset's labeled split."""
    settings = get_settings()
    model_rec = (
        db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == body.model_id).first()
    )
    if model_rec is None:
        raise HTTPException(status_code=404, detail="Reference model not found.")
    ds_rec = db.query(DatasetRecord).filter(DatasetRecord.id == body.dataset_id).first()
    if ds_rec is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")

    if body.calibration_method and body.split != "val":
        raise HTTPException(
            status_code=400,
            detail="Threshold selection is only allowed on the 'val' split, never held-out 'test'.",
        )

    manifest_path = ensure_within_root(
        settings.data_dir / ds_rec.manifest_rel_path, root=settings.root
    )
    if not manifest_path.exists():
        raise HTTPException(status_code=404, detail="Dataset manifest missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    split_items = [it for it in manifest.get("items", []) if it.get("split") == body.split]
    if not split_items:
        raise HTTPException(
            status_code=400, detail=f"No images found for split '{body.split}' in dataset."
        )

    try:
        detector = model_cache.get(model_rec, settings)
    except AnomalyModelError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    cfg = json.loads(model_rec.config_json or "{}")
    grid_size = int(cfg.get("grid_size", detector.grid_size))
    extractor = get_feature_extractor(model_rec.feature_extractor, grid_size=grid_size)
    ds_root = ensure_within_root(settings.data_dir / ds_rec.root_rel_path, root=settings.root)

    labels: list[int] = []
    scores: list[float] = []
    latencies: list[float] = []
    for it in split_items:
        img_path = ensure_within_root(ds_root / it["rel_path"], root=ds_root)
        raw = img_path.read_bytes()
        _, rgb = decode_and_validate_image(raw, img_path.name, settings)
        t0 = time.perf_counter()
        lb, _ = preprocess_image(rgb, target_size=model_rec.image_size)
        feats = extractor.extract(lb)
        pred = detector.predict(feats)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        labels.append(1 if it["label"] == "anomaly" else 0)
        scores.append(float(pred.image_score))

    cal_info: dict[str, Any] = {}
    cal_method = "none"
    threshold = float(model_rec.threshold)
    if body.calibration_method:
        try:
            cal_info = select_validation_threshold(labels, scores, method=body.calibration_method)
            threshold = float(cal_info["threshold"])
            cal_method = cal_info["method"]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    ev = evaluate_predictions(labels, scores, threshold=threshold, latencies_ms=latencies)
    payload = {
        **ev.to_dict(),
        "split": body.split,
        "algorithm": model_rec.algorithm,
        "feature_extractor": model_rec.feature_extractor,
        "extractor_device": getattr(extractor, "device", "cpu"),
        "calibration": cal_info,
        "leakage_hash_count": ds_rec.leakage_hash_count,
    }
    rec = BenchmarkRunRecord(
        name=body.name,
        model_id=model_rec.id,
        dataset_id=ds_rec.id,
        threshold_used=ev.threshold,
        calibration_method=cal_method,
        auroc=ev.auroc,
        average_precision=ev.average_precision,
        precision=ev.precision,
        recall=ev.recall,
        f1=ev.f1,
        fpr=ev.fpr,
        fnr=ev.fnr,
        sample_count=ev.sample_count,
        mean_latency_ms=ev.mean_latency_ms,
        metrics_json=json.dumps(payload),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _serialize_benchmark(rec)


@router.delete("/benchmarks/{benchmark_id}")
def delete_benchmark(benchmark_id: str, db: Session = Depends(get_db)) -> dict[str, str]:
    rec = db.query(BenchmarkRunRecord).filter(BenchmarkRunRecord.id == benchmark_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Benchmark run not found.")
    db.delete(rec)
    db.commit()
    return {"status": "deleted", "id": benchmark_id}


@router.post("/benchmarks/{benchmark_id}/apply-threshold", response_model=ModelOut)
def apply_benchmark_threshold_to_model(
    benchmark_id: str, db: Session = Depends(get_db)
) -> ModelOut:
    """Promote a validation-split benchmark threshold onto its associated model record."""
    bm = db.query(BenchmarkRunRecord).filter(BenchmarkRunRecord.id == benchmark_id).first()
    if bm is None:
        raise HTTPException(status_code=404, detail="Benchmark run not found.")
    if not bm.model_id:
        raise HTTPException(status_code=400, detail="Benchmark run is not linked to a model.")
    metrics = json.loads(bm.metrics_json or "{}")
    if metrics.get("split") == "test":
        raise HTTPException(
            status_code=400,
            detail="Cannot promote a threshold derived from the held-out 'test' split.",
        )
    if bm.calibration_method == "none":
        raise HTTPException(
            status_code=400,
            detail="Benchmark run does not contain a validation-selected threshold.",
        )
    model_rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == bm.model_id).first()
    if model_rec is None:
        raise HTTPException(status_code=404, detail="Associated reference model not found.")
    model_rec.threshold = float(bm.threshold_used)
    model_rec.score_is_calibrated = False  # Youden/F1 threshold is NOT probability calibration
    db.commit()
    db.refresh(model_rec)
    return _serialize_model(model_rec)


# --- Adaptive Feature-Extractor Recommendation Endpoints ---


from fastapi import Response
from pydantic import BaseModel


class RecommendationCreateIn(BaseModel):
    dataset_id: str
    policy: str = "balanced"
    candidates: list[str] | None = None
    seed: int = 42
    image_size: int = 512
    grid_size: int = 32
    max_memory_patches: int = 4096


class RecommendationReviewIn(BaseModel):
    notes: str = ""


@router.post("/recommendations", status_code=status.HTTP_202_ACCEPTED)
def create_recommendation(
    payload: RecommendationCreateIn,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from aegis.services.recommendations import (
        create_recommendation_run,
        serialize_recommendation_run,
        start_recommendation_background,
    )

    settings = get_settings()
    try:
        rec = create_recommendation_run(
            db,
            settings,
            dataset_id=payload.dataset_id,
            policy=payload.policy,
            candidates=payload.candidates,
            seed=payload.seed,
            image_size=payload.image_size,
            grid_size=payload.grid_size,
            max_memory_patches=payload.max_memory_patches,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    start_recommendation_background(rec.id, settings)
    return serialize_recommendation_run(rec, settings)


@router.get("/recommendations")
def list_recommendations(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    from aegis.db.models import RecommendationRun
    from aegis.services.recommendations import serialize_recommendation_run

    settings = get_settings()
    rows = db.query(RecommendationRun).order_by(RecommendationRun.created_at.desc()).limit(limit).all()
    return [serialize_recommendation_run(r, settings) for r in rows]


@router.get("/recommendations/{run_id}")
def get_recommendation(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    from aegis.db.models import RecommendationRun
    from aegis.services.recommendations import serialize_recommendation_run

    settings = get_settings()
    rec = db.query(RecommendationRun).filter(RecommendationRun.id == run_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Recommendation run not found.")
    return serialize_recommendation_run(rec, settings)


@router.post("/recommendations/{run_id}/cancel")
def cancel_recommendation(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    from aegis.services.recommendations import (
        cancel_recommendation_run,
        serialize_recommendation_run,
    )

    settings = get_settings()
    try:
        rec = cancel_recommendation_run(db, run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return serialize_recommendation_run(rec, settings)


@router.post("/recommendations/{run_id}/approve")
def approve_recommendation(
    run_id: str,
    payload: RecommendationReviewIn | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from aegis.services.recommendations import (
        approve_recommendation_run,
        serialize_recommendation_run,
    )

    settings = get_settings()
    try:
        rec = approve_recommendation_run(db, settings, run_id, notes=(payload.notes if payload else ""))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return serialize_recommendation_run(rec, settings)


@router.post("/recommendations/{run_id}/reject")
def reject_recommendation(
    run_id: str,
    payload: RecommendationReviewIn | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from aegis.services.recommendations import (
        reject_recommendation_run,
        serialize_recommendation_run,
    )

    settings = get_settings()
    try:
        rec = reject_recommendation_run(db, run_id, notes=(payload.notes if payload else ""))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return serialize_recommendation_run(rec, settings)


@router.get("/recommendations/{run_id}/export")
def export_recommendation(run_id: str, db: Session = Depends(get_db)) -> Response:
    from aegis.db.models import RecommendationRun
    from aegis.services.recommendations import serialize_recommendation_run

    settings = get_settings()
    rec = db.query(RecommendationRun).filter(RecommendationRun.id == run_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Recommendation run not found.")
    data = serialize_recommendation_run(rec, settings)
    return Response(
        content=json.dumps(data, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="aegis_recommendation_{run_id}.json"'},
    )


# ---------------------------------------------------------------------------
# Operational Audit Ledger (local-only; no auth/RBAC boundary yet)
# ---------------------------------------------------------------------------


@router.get("/audit/events")
def get_audit_events(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    event_type: str | None = Query(None),
    outcome: str | None = Query(None),
    actor: str | None = Query(None),
    record_id: str | None = Query(None),
    ascending: bool = Query(True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from aegis.services.audit import list_audit_events

    return list_audit_events(
        db,
        limit=limit,
        offset=offset,
        event_type=event_type,
        outcome=outcome,
        actor=actor,
        record_id=record_id,
        ascending=ascending,
    )


@router.get("/audit/verify")
def verify_audit_ledger(db: Session = Depends(get_db)) -> dict[str, Any]:
    from aegis.services.audit import verify_persisted_audit_chain

    return verify_persisted_audit_chain(db)


@router.get("/audit/checkpoint")
def get_audit_checkpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    from aegis.services.audit import export_audit_checkpoint

    return export_audit_checkpoint(db)


# ---------------------------------------------------------------------------
# Permanent Historical Validation Register & Export
# ---------------------------------------------------------------------------


def _load_history_register(settings: Any) -> dict[str, Any]:
    hist_dir = settings.root / "docs" / "validation" / "complete_history"
    reg_v3 = ensure_within_root(hist_dir / "image_history_register_v3.json", root=settings.root)
    reg_v2 = ensure_within_root(hist_dir / "image_history_register.json", root=settings.root)
    reg_path = reg_v3 if reg_v3.is_file() else reg_v2
    if not reg_path.is_file():
        return {"records": [], "summary": {}, "dataset_splits": {}, "model_comparison": []}
    return json.loads(reg_path.read_text(encoding="utf-8"))


@router.get("/history/register")
def get_history_register() -> dict[str, Any]:
    """Return the complete permanent historical image register (originals, baseline vs corrected)."""
    settings = get_settings()
    return _load_history_register(settings)


@router.get("/history/export")
def export_history_register(image_id: str | None = Query(None)) -> Response:
    """Export either the complete project history register or one individual record as JSON."""
    settings = get_settings()
    data = _load_history_register(settings)
    if image_id:
        match = next((r for r in data.get("records", []) if r.get("image_id") == image_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail=f"Historical record '{image_id}' not found.")
        payload = match
        fname = f"aegis_history_{image_id}.json"
    else:
        payload = data
        fname = "aegis_complete_image_history.json"
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/history/assets/{image_id}/{kind}")
def get_history_asset(image_id: str, kind: str):
    """Serve historical comparison images strictly confined within AEGIS_ROOT."""
    settings = get_settings()
    data = _load_history_register(settings)
    rec = next((r for r in data.get("records", []) if r.get("image_id") == image_id), None)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Historical record '{image_id}' not found.")
    assets = rec.get("assets", {})
    rel_path = assets.get(kind)
    if not rel_path:
        raise HTTPException(status_code=404, detail=f"Historical asset '{kind}' unavailable for '{image_id}'.")
    resolved = ensure_within_root(settings.root / rel_path, root=settings.root)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="Historical asset file missing on disk.")
    ext = resolved.suffix.lower()
    media = "image/jpeg" if ext in (".jpg", ".jpeg") else ("application/pdf" if ext == ".pdf" else "image/png")
    return FileResponse(path=str(resolved), media_type=media)
