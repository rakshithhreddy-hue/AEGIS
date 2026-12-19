"""Bounded sequential local batch inspection runner with persistence and cancellation."""

from __future__ import annotations

import csv
import io
import json
import threading

from sqlalchemy.orm import Session

from aegis.core.config import Settings
from aegis.core.paths import sanitize_filename
from aegis.db.models import BatchItemRecord, BatchJobRecord
from aegis.db.session import get_session_factory
from aegis.services.inspection import run_inspection

# Strictly bounded to 1 concurrent batch runner to protect 8 GB RAM hosts.
_batch_semaphore = threading.Semaphore(1)


def recover_interrupted_batches(db: Session) -> int:
    """Mark jobs stranded in pending/running after an unexpected restart as interrupted."""
    stranded = (
        db.query(BatchJobRecord)
        .filter(BatchJobRecord.status.in_(["pending", "running"]))
        .all()
    )
    for job in stranded:
        job.status = "interrupted"
        job.error_message = "Job interrupted by server restart before completion."
    if stranded:
        db.commit()
    return len(stranded)


def _execute_batch(
    job_id: str,
    settings: Settings,
    payloads: list[tuple[str, bytes]],
    model_id: str | None,
    overlay_opacity: float,
    block_on_quality_fail: bool,
) -> None:
    session_factory = get_session_factory()
    with _batch_semaphore:
        db = session_factory()
        try:
            job = db.query(BatchJobRecord).filter(BatchJobRecord.id == job_id).first()
            if job is None:
                return
            job.status = "running"
            db.commit()

            for fname, raw in payloads:
                db.refresh(job)
                if job.cancel_requested:
                    item = BatchItemRecord(
                        batch_id=job_id,
                        filename=sanitize_filename(fname),
                        status="cancelled",
                        reliability_state="processing_failed",
                        error_message="Batch cancelled by user.",
                    )
                    db.add(item)
                    job.processed_items += 1
                    job.failed_items += 1
                    db.commit()
                    continue

                item = BatchItemRecord(
                    batch_id=job_id,
                    filename=sanitize_filename(fname),
                    status="pending",
                )
                db.add(item)
                db.commit()

                try:
                    rec = run_inspection(
                        db=db,
                        settings=settings,
                        raw_bytes=raw,
                        filename=fname,
                        model_id=model_id,
                        overlay_opacity=overlay_opacity,
                        block_on_quality_fail=block_on_quality_fail,
                    )
                    item.inspection_id = rec.id
                    item.status = "succeeded"
                    item.reliability_state = rec.reliability_state
                    item.anomaly_detected = rec.anomaly_detected
                    item.anomaly_score = rec.anomaly_score
                    job.succeeded_items += 1
                    if rec.anomaly_detected:
                        job.anomaly_count += 1
                except Exception as exc:  # noqa: BLE001
                    item.status = "failed"
                    item.reliability_state = "processing_failed"
                    item.error_message = str(exc)
                    job.failed_items += 1

                job.processed_items += 1
                db.commit()

            db.refresh(job)
            if job.cancel_requested:
                job.status = "cancelled"
            elif job.failed_items > 0 and job.succeeded_items > 0:
                job.status = "completed_with_errors"
            elif job.failed_items > 0 and job.succeeded_items == 0:
                job.status = "failed"
            else:
                job.status = "completed"
            db.commit()
        except Exception as exc:  # noqa: BLE001
            job = db.query(BatchJobRecord).filter(BatchJobRecord.id == job_id).first()
            if job is not None:
                job.status = "failed"
                job.error_message = str(exc)
                db.commit()
        finally:
            db.close()


def create_and_run_batch(
    db: Session,
    settings: Settings,
    name: str,
    payloads: list[tuple[str, bytes]],
    model_id: str | None = None,
    overlay_opacity: float = 0.45,
    block_on_quality_fail: bool = True,
    run_sync: bool = False,
) -> BatchJobRecord:
    """Create a batch job and execute sequentially in-process or in a bounded worker thread."""
    if not payloads:
        raise ValueError("Batch requires at least one uploaded image.")
    if len(payloads) > 50:
        raise ValueError("Batch size limit exceeded (max 50 images per local batch).")

    job = BatchJobRecord(
        name=name.strip() or "Batch Inspection",
        model_id=model_id or None,
        status="pending",
        total_items=len(payloads),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if run_sync:
        _execute_batch(job.id, settings, payloads, model_id, overlay_opacity, block_on_quality_fail)
        db.refresh(job)
        return job

    worker = threading.Thread(
        target=_execute_batch,
        args=(job.id, settings, payloads, model_id, overlay_opacity, block_on_quality_fail),
        daemon=True,
    )
    worker.start()
    return job


def export_batch_json(job: BatchJobRecord, items: list[BatchItemRecord]) -> str:
    payload = {
        "batch_id": job.id,
        "name": job.name,
        "model_id": job.model_id,
        "status": job.status,
        "total_items": job.total_items,
        "processed_items": job.processed_items,
        "succeeded_items": job.succeeded_items,
        "failed_items": job.failed_items,
        "anomaly_count": job.anomaly_count,
        "items": [
            {
                "id": it.id,
                "filename": it.filename,
                "inspection_id": it.inspection_id,
                "status": it.status,
                "reliability_state": it.reliability_state,
                "anomaly_detected": it.anomaly_detected,
                "anomaly_score": it.anomaly_score,
                "error_message": it.error_message,
            }
            for it in items
        ],
    }
    return json.dumps(payload, indent=2)


def export_batch_csv(items: list[BatchItemRecord]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "item_id",
            "filename",
            "inspection_id",
            "status",
            "reliability_state",
            "anomaly_detected",
            "anomaly_score",
            "error_message",
        ]
    )
    for it in items:
        writer.writerow(
            [
                it.id,
                it.filename,
                it.inspection_id or "",
                it.status,
                it.reliability_state,
                "" if it.anomaly_detected is None else str(it.anomaly_detected),
                "" if it.anomaly_score is None else f"{it.anomaly_score:.4f}",
                it.error_message,
            ]
        )
    return buf.getvalue()
