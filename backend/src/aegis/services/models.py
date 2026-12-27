"""Model lifecycle, training, artifact integrity verification, and lazy caching service."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from aegis.core.config import Settings
from aegis.core.paths import ensure_within_root
from aegis.db.models import ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError, BaseAnomalyDetector, create_detector
from aegis.engines.compatibility import check_model_dataset_compatibility
from aegis.engines.features import (
    feature_cache_status,
    get_feature_extractor,
    unload_feature_extractors,
)
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.preprocessing import preprocess_image
from aegis.services.audit import record_audit_event


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ModelCache:
    """Bounded single-model lazy cache to respect 8 GB RAM constraints."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cached_id: str | None = None
        self._cached_model: BaseAnomalyDetector | None = None

    def get(
        self,
        record: ReferenceModelRecord,
        settings: Settings,
        target_category: str | None = None,
        target_dataset_fingerprint: str | None = None,
    ) -> BaseAnomalyDetector:
        if record.status != "ready" or not record.artifact_path:
            raise AnomalyModelError(f"Model '{record.name}' is not ready (status={record.status}).")
        if target_category is not None:
            compat = verify_model_compatibility(
                record,
                target_category=target_category,
                target_dataset_fingerprint=target_dataset_fingerprint,
            )
            if not compat["compatible"]:
                raise AnomalyModelError(
                    f"Model load blocked ({compat['status']}): {compat['reason']}"
                )
        else:
            compat = verify_model_compatibility(record, target_category=None)
            if compat["status"] in (
                "INSUFFICIENT_PERFORMANCE",
                "INSUFFICIENT_EVIDENCE",
                "RESOURCE_EXCLUDED",
            ):
                raise AnomalyModelError(
                    f"Model load blocked ({compat['status']}): {compat['reason']}"
                )
        with self._lock:
            if self._cached_id == record.id and self._cached_model is not None:
                return self._cached_model
            artifact = ensure_within_root(
                settings.data_dir / record.artifact_path, root=settings.root
            )
            if not artifact.exists():
                raise AnomalyModelError(f"Model artifact missing for '{record.name}'.")
            # Integrity verification before deserialising pickle artifact.
            if record.artifact_sha256:
                actual = _sha256_file(artifact)
                if actual != record.artifact_sha256:
                    raise AnomalyModelError(
                        f"Model artifact integrity mismatch for '{record.name}' — load blocked."
                    )
            loaded = BaseAnomalyDetector.load(artifact)
            self._cached_id = record.id
            self._cached_model = loaded
            return loaded

    def invalidate(self, model_id: str | None = None) -> None:
        with self._lock:
            if model_id is None or self._cached_id == model_id:
                self._cached_id = None
                self._cached_model = None
        if model_id is None:
            unload_feature_extractors()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "loaded_model_id": self._cached_id,
                **feature_cache_status(),
            }


model_cache = ModelCache()


def create_draft_model(
    db: Session,
    name: str,
    description: str,
    algorithm: str,
    feature_extractor_name: str,
    image_size: int,
    grid_size: int = 16,
) -> ReferenceModelRecord:
    """Register an untrained model record before fitting on normal references."""
    if algorithm not in ("padim_lite", "patchcore_lite"):
        raise ValueError(
            f"Unsupported algorithm '{algorithm}'. Supported: padim_lite, patchcore_lite."
        )
    # Validate extractor name early
    _ = get_feature_extractor(feature_extractor_name, grid_size=grid_size)
    record = ReferenceModelRecord(
        name=name.strip(),
        description=description.strip(),
        algorithm=algorithm,
        feature_extractor=feature_extractor_name,
        image_size=image_size,
        status="untrained",
        is_active=False,
        config_json=json.dumps(
            {
                "grid_size": grid_size,
                "image_size": image_size,
                "feature_extractor": feature_extractor_name,
            }
        ),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def fit_existing_model(
    db: Session,
    settings: Settings,
    record: ReferenceModelRecord,
    files: list[tuple[str, bytes]],
    detector_config: dict[str, Any] | None = None,
) -> ReferenceModelRecord:
    """Fit a registered model record on validated normal-reference images."""
    min_refs = 2 if record.algorithm == "padim_lite" else 1
    if len(files) < min_refs:
        raise AnomalyModelError(
            f"Algorithm '{record.algorithm}' requires at least {min_refs} normal reference "
            f"image(s), got {len(files)}."
        )
    cfg = json.loads(record.config_json or "{}")
    grid_size = int(cfg.get("grid_size", 16))

    t0 = time.perf_counter()
    try:
        extractor = get_feature_extractor(record.feature_extractor, grid_size=grid_size)
        feature_tensors = []
        for fname, raw in files:
            _, rgb = decode_and_validate_image(raw, fname, settings)
            letterboxed, _ = preprocess_image(rgb, target_size=record.image_size)
            feature_tensors.append(extractor.extract(letterboxed))

        detector = create_detector(record.algorithm, detector_config)
        metrics = detector.fit(feature_tensors)
        fit_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        metrics["fit_time_ms"] = fit_ms
        metrics["grid_size"] = grid_size
        metrics["feature_dim"] = extractor.feature_dim
        metrics["extractor_device"] = getattr(extractor, "device", "cpu")

        artifact_path = ensure_within_root(
            settings.models_dir / f"{record.id}.pkl", root=settings.root
        )
        detector.save(artifact_path)
        digest = _sha256_file(artifact_path)

        record.status = "ready"
        record.artifact_path = artifact_path.relative_to(settings.data_dir).as_posix()
        record.artifact_sha256 = digest
        record.reference_count = len(feature_tensors)
        record.threshold = detector.threshold
        record.score_mean = detector.score_mean
        record.score_std = detector.score_std
        record.score_max = detector.score_max
        record.score_is_calibrated = False
        record.error_message = ""
        record.metrics_json = json.dumps(metrics)
        db.commit()
        db.refresh(record)
        model_cache.invalidate(record.id)
        return record
    except Exception as exc:
        record.status = "failed"
        record.error_message = str(exc)
        db.commit()
        db.refresh(record)
        raise


def train_reference_model(
    db: Session,
    settings: Settings,
    name: str,
    description: str,
    algorithm: str,
    feature_extractor_name: str,
    image_size: int,
    files: list[tuple[str, bytes]],
    grid_size: int = 16,
    detector_config: dict[str, Any] | None = None,
) -> ReferenceModelRecord:
    """One-shot create + fit normal-reference model."""
    min_refs = 2 if algorithm == "padim_lite" else 1
    if len(files) < min_refs:
        raise AnomalyModelError(
            f"Algorithm '{algorithm}' requires at least {min_refs} normal reference image(s), "
            f"got {len(files)}."
        )
    record = create_draft_model(
        db=db,
        name=name,
        description=description,
        algorithm=algorithm,
        feature_extractor_name=feature_extractor_name,
        image_size=image_size,
        grid_size=grid_size,
    )
    return fit_existing_model(db, settings, record, files, detector_config=detector_config)


def activate_model(
    db: Session,
    model_id: str,
    target_category: str | None = None,
    target_dataset_fingerprint: str | None = None,
) -> ReferenceModelRecord:
    """Mark a ready model as the single active default model.

    Enforces category/qualification compatibility before clearing any existing active model.
    """
    target = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if target is None:
        raise ValueError(f"Reference model '{model_id}' not found.")
    if target.status != "ready":
        raise AnomalyModelError(
            f"Only 'ready' models can be activated (model status is '{target.status}')."
        )
    if target_category is not None:
        compat = verify_model_compatibility(
            target,
            target_category=target_category,
            target_dataset_fingerprint=target_dataset_fingerprint,
        )
        if not compat["compatible"]:
            raise AnomalyModelError(
                f"Model activation blocked ({compat['status']}): {compat['reason']}"
            )
    else:
        compat = verify_model_compatibility(target, target_category=None)
        if compat["status"] in (
            "INSUFFICIENT_PERFORMANCE",
            "INSUFFICIENT_EVIDENCE",
            "RESOURCE_EXCLUDED",
        ):
            raise AnomalyModelError(
                f"Model activation blocked ({compat['status']}): {compat['reason']}"
            )
    db.query(ReferenceModelRecord).update({ReferenceModelRecord.is_active: False})
    target.is_active = True
    record_audit_event(
        db,
        event_type="model_activated",
        record_id=target.id,
        outcome="success",
        details={
            "name": target.name,
            "feature_extractor": target.feature_extractor,
            "target_category": target_category,
        },
    )
    db.commit()
    db.refresh(target)
    return target


def deactivate_model(db: Session, model_id: str) -> ReferenceModelRecord:
    """Clear the active flag on a reference model."""
    target = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if target is None:
        raise ValueError(f"Reference model '{model_id}' not found.")
    target.is_active = False
    record_audit_event(
        db,
        event_type="model_deactivated",
        record_id=target.id,
        outcome="success",
        details={"name": target.name},
    )
    db.commit()
    db.refresh(target)
    return target


def verify_model_compatibility(
    record: ReferenceModelRecord,
    target_category: str | None,
    target_dataset_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Evaluate a persisted model record's category and provenance compatibility safely."""
    try:
        parsed = json.loads(record.config_json or "{}")
    except (TypeError, json.JSONDecodeError):
        parsed = {}
    return check_model_dataset_compatibility(
        parsed if isinstance(parsed, dict) else {},
        target_category=target_category,
        target_dataset_fingerprint=target_dataset_fingerprint,
    )


def verify_model_integrity(
    db: Session, settings: Settings, model_id: str
) -> dict[str, Any]:
    """Verify artifact existence and SHA-256 checksum without deserializing untrusted pickle."""
    rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == model_id).first()
    if rec is None:
        raise ValueError(f"Reference model '{model_id}' not found.")

    if rec.status != "ready" or not rec.artifact_path:
        return {
            "model_id": rec.id,
            "name": rec.name,
            "status": rec.status,
            "integrity_ok": False,
            "reason": f"Model is not ready (status={rec.status}).",
            "expected_sha256": rec.artifact_sha256 or "",
            "actual_sha256": "",
        }

    artifact = ensure_within_root(settings.data_dir / rec.artifact_path, root=settings.root)
    if not artifact.exists():
        return {
            "model_id": rec.id,
            "name": rec.name,
            "status": rec.status,
            "integrity_ok": False,
            "reason": "Model artifact file is missing on disk.",
            "expected_sha256": rec.artifact_sha256 or "",
            "actual_sha256": "",
        }

    actual = _sha256_file(artifact)
    expected = rec.artifact_sha256 or ""
    ok = bool(expected) and (actual == expected)
    return {
        "model_id": rec.id,
        "name": rec.name,
        "status": rec.status,
        "integrity_ok": ok,
        "reason": "Checksum verified." if ok else (
            "No expected SHA-256 recorded." if not expected else "SHA-256 mismatch detected."
        ),
        "expected_sha256": expected,
        "actual_sha256": actual,
        "artifact_size_bytes": artifact.stat().st_size,
    }
