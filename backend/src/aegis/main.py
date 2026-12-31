"""FastAPI application entrypoint for AEGIS — Spatial Intelligence."""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aegis import __version__
from aegis.api.routes import router
from aegis.core.config import get_settings
from aegis.db.models import ReferenceModelRecord
from aegis.db.session import get_session_factory, init_db
from aegis.engines.features import get_feature_extractor
from aegis.services.batch import recover_interrupted_batches
from aegis.services.models import model_cache

logger = logging.getLogger(__name__)


def _prewarm_active_model(db, settings) -> None:
    """Warm up the active model and extractor in memory for fast first inspection."""
    try:
        active = (
            db.query(ReferenceModelRecord)
            .filter(ReferenceModelRecord.is_active.is_(True), ReferenceModelRecord.status == "ready")
            .order_by(ReferenceModelRecord.updated_at.desc())
            .first()
        )
        if active is None:
            return
        det = model_cache.get(active, settings)
        cfg = json.loads(active.config_json or "{}")
        grid_size = int(cfg.get("grid_size", det.grid_size))
        ex = get_feature_extractor(active.feature_extractor, grid_size=grid_size)
        import numpy as np

        dummy = np.zeros((active.image_size, active.image_size, 3), dtype=np.uint8)
        ex.extract(dummy)
        logger.info("Pre-warmed active model '%s' (%s).", active.name, active.feature_extractor)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Skipping active model pre-warm: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    _ = (
        settings.uploads_dir,
        settings.derived_dir,
        settings.models_dir,
        settings.features_dir,
        settings.reports_dir,
        settings.db_dir,
        settings.logs_dir,
    )
    init_db()
    # Recover any batch jobs stranded by an unexpected server restart.
    db = get_session_factory()()
    try:
        recover_interrupted_batches(db)
        _prewarm_active_model(db, settings)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AEGIS — Spatial Intelligence API",
        version=__version__,
        description=(
            "Local-first industrial static-image visual anomaly detection and localisation platform."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
