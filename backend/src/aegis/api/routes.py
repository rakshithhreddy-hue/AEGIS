"""FastAPI route handlers for AEGIS — Spatial Intelligence."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from aegis import __version__
from aegis.core.config import get_settings
from aegis.core.hardware import probe_hardware
from aegis.core.paths import ensure_within_root
from aegis.db.models import InspectionRecord, ReferenceModelRecord
from aegis.db.session import get_db
from aegis.engines.anomaly import AnomalyModelError
from aegis.engines.ingestion import IngestionError
from aegis.schemas import InspectionOut, ModelOut, ThresholdUpdateIn
from aegis.services.inspection import run_inspection
from aegis.services.models import model_cache, train_reference_model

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
        abstained=rec.abstained,
        abstention_reason=rec.abstention_reason,
        review_required=rec.review_required,
        anomaly_detected=rec.anomaly_detected,
        anomaly_score=rec.anomaly_score,
        threshold_used=rec.threshold_used,
        score_is_calibrated=rec.score_is_calibrated,
        inference_ms=rec.inference_ms,
        region_count=rec.region_count,
        anomalous_area_ratio=rec.anomalous_area_ratio,
        regions=json.loads(rec.regions_json or "[]"),
        provenance=json.loads(rec.provenance_json or "{}"),
        artifacts={
            "original": _artifact_url(rec.original_rel_path, "original", rec.id),
            "heatmap": _artifact_url(rec.heatmap_rel_path, "heatmap", rec.id),
            "overlay": _artifact_url(rec.overlay_rel_path, "overlay", rec.id),
            "mask": _artifact_url(rec.mask_rel_path, "mask", rec.id),
            "report": _artifact_url(rec.report_rel_path, "report", rec.id),
        },
        created_at=rec.created_at,
    )


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    model_count = db.query(ReferenceModelRecord).count()
    inspection_count = db.query(InspectionRecord).count()
    return {
        "status": "ok",
        "service": "AEGIS — Spatial Intelligence",
        "version": __version__,
        "scope": "static_images_only",
        "models_count": model_count,
        "inspections_count": inspection_count,
        "cache": model_cache.status(),
    }


@router.get("/system/hardware")
def get_hardware_info() -> dict[str, Any]:
    settings = get_settings()
    info = probe_hardware()
    info["aegis_root"] = str(settings.root)
    return info


@router.post("/system/unload-model")
def unload_cached_model() -> dict[str, str]:
    model_cache.invalidate()
    return {"status": "unloaded"}


@router.get("/models", response_model=list[ModelOut])
def list_models(db: Session = Depends(get_db)) -> list[ModelOut]:
    rows = db.query(ReferenceModelRecord).order_by(ReferenceModelRecord.created_at.desc()).all()
    return [_serialize_model(r) for r in rows]


@router.get("/models/{model_id}", response_model=ModelOut)
def get_model(model_id: str, db: Session = Depends(get_db)) -> ModelOut:
    rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Reference model not found.")
    return _serialize_model(rec)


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
    except AnomalyModelError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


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


@router.post("/inspections", response_model=InspectionOut, status_code=status.HTTP_201_CREATED)
async def create_inspection(
    file: UploadFile = File(...),
    model_id: str | None = Form(None),
    overlay_opacity: float = Form(0.45),
    block_on_quality_fail: bool = Form(True),
    threshold_override: float | None = Form(None),
    db: Session = Depends(get_db),
) -> InspectionOut:
    settings = get_settings()
    raw = await file.read()
    try:
        rec = run_inspection(
            db=db,
            settings=settings,
            raw_bytes=raw,
            filename=file.filename or "image.png",
            model_id=model_id or None,
            overlay_opacity=overlay_opacity,
            block_on_quality_fail=block_on_quality_fail,
            threshold_override=threshold_override,
        )
        return _serialize_inspection(rec)
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AnomalyModelError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/inspections", response_model=list[InspectionOut])
def list_inspections(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[InspectionOut]:
    rows = (
        db.query(InspectionRecord)
        .order_by(InspectionRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    return [_serialize_inspection(r) for r in rows]


@router.get("/inspections/{inspection_id}", response_model=InspectionOut)
def get_inspection(inspection_id: str, db: Session = Depends(get_db)) -> InspectionOut:
    rec = db.query(InspectionRecord).filter(InspectionRecord.id == inspection_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")
    return _serialize_inspection(rec)


@router.get("/inspections/{inspection_id}/artifacts/{kind}")
def get_inspection_artifact(inspection_id: str, kind: str, db: Session = Depends(get_db)):
    settings = get_settings()
    rec = db.query(InspectionRecord).filter(InspectionRecord.id == inspection_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Inspection not found.")

    mapping = {
        "original": (rec.original_rel_path, rec.content_type),
        "heatmap": (rec.heatmap_rel_path, "image/png"),
        "overlay": (rec.overlay_rel_path, "image/png"),
        "mask": (rec.mask_rel_path, "image/png"),
        "report": (rec.report_rel_path, "application/json"),
    }
    if kind not in mapping:
        raise HTTPException(status_code=400, detail=f"Unknown artifact kind '{kind}'.")

    rel_path, media_type = mapping[kind]
    if not rel_path:
        raise HTTPException(status_code=404, detail=f"Artifact '{kind}' not available for this inspection.")

    resolved = ensure_within_root(settings.data_dir / rel_path, root=settings.root)
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="Artifact file missing on disk.")
    return FileResponse(resolved, media_type=media_type, filename=resolved.name)
