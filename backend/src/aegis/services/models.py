"""Model training, lazy loading, caching, and artifact management service."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from sqlalchemy.orm import Session

from aegis.core.config import Settings
from aegis.core.paths import ensure_within_root
from aegis.db.models import ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError, BaseAnomalyDetector, create_detector
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.preprocessing import preprocess_image


class ModelCache:
    """Bounded single-model lazy cache to respect 8 GB RAM constraints."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cached_id: str | None = None
        self._cached_model: BaseAnomalyDetector | None = None

    def get(self, record: ReferenceModelRecord, settings: Settings) -> BaseAnomalyDetector:
        if record.status != "ready" or not record.artifact_path:
            raise AnomalyModelError(f"Model '{record.name}' is not ready (status={record.status}).")
        with self._lock:
            if self._cached_id == record.id and self._cached_model is not None:
                return self._cached_model
            artifact = ensure_within_root(settings.data_dir / record.artifact_path, root=settings.root)
            loaded = BaseAnomalyDetector.load(artifact)
            self._cached_id = record.id
            self._cached_model = loaded
            return loaded

    def invalidate(self, model_id: str | None = None) -> None:
        with self._lock:
            if model_id is None or self._cached_id == model_id:
                self._cached_id = None
                self._cached_model = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"loaded_model_id": self._cached_id}


model_cache = ModelCache()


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
    """Validate normal reference images, extract features, fit detector, and persist artifact."""
    min_refs = 2 if algorithm == "padim_lite" else 1
    if len(files) < min_refs:
        raise AnomalyModelError(
            f"Algorithm '{algorithm}' requires at least {min_refs} normal reference image(s), got {len(files)}."
        )

    record = ReferenceModelRecord(
        name=name.strip(),
        description=description.strip(),
        algorithm=algorithm,
        feature_extractor=feature_extractor_name,
        image_size=image_size,
        status="untrained",
        config_json=json.dumps(
            {
                "grid_size": grid_size,
                "image_size": image_size,
                "feature_extractor": feature_extractor_name,
                **(detector_config or {}),
            }
        ),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    t0 = time.perf_counter()
    try:
        extractor = get_feature_extractor(feature_extractor_name, grid_size=grid_size)
        feature_tensors = []
        for fname, raw in files:
            _, rgb = decode_and_validate_image(raw, fname, settings)
            letterboxed, _ = preprocess_image(rgb, target_size=image_size)
            feature_tensors.append(extractor.extract(letterboxed))

        detector = create_detector(algorithm, detector_config)
        metrics = detector.fit(feature_tensors)
        fit_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        metrics["fit_time_ms"] = fit_ms
        metrics["grid_size"] = grid_size
        metrics["feature_dim"] = extractor.feature_dim

        artifact_path = ensure_within_root(
            settings.models_dir / f"{record.id}.pkl", root=settings.root
        )
        detector.save(artifact_path)

        record.status = "ready"
        record.artifact_path = artifact_path.relative_to(settings.data_dir).as_posix()
        record.reference_count = len(feature_tensors)
        record.threshold = detector.threshold
        record.score_mean = detector.score_mean
        record.score_std = detector.score_std
        record.score_max = detector.score_max
        record.score_is_calibrated = False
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
