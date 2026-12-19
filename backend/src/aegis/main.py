"""FastAPI application entrypoint for AEGIS — Spatial Intelligence."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aegis import __version__
from aegis.api.routes import router
from aegis.core.config import get_settings
from aegis.db.session import get_session_factory, init_db
from aegis.services.batch import recover_interrupted_batches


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
