"""Regression tests for Phase 25: recommendation service, persistence, and FastAPI endpoints."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core.config import Settings
from aegis.db.models import Base, RecommendationRun, ReferenceModelRecord
from aegis.db.session import get_db
from aegis.main import create_app
from aegis.services.recommendations import (
    approve_recommendation_run,
    cancel_recommendation_run,
    create_recommendation_run,
    execute_recommendation_run,
    mark_interrupted_recommendation_runs,
    reject_recommendation_run,
)


def _make_img(path: Path, seed: int, defect: bool = False) -> None:
    rng = np.random.default_rng(seed)
    img = rng.integers(80, 130, (64, 64, 3), dtype=np.uint8)
    if defect:
        img[20:40, 20:40] = 245
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)


def _make_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    s = Settings(
        data_dir=data_dir,
        db_path=data_dir / "db" / "test_aegis.db",
        models_dir=data_dir / "models",
        uploads_dir=data_dir / "uploads",
        reports_dir=data_dir / "reports",
    )
    s.db_path.parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(f"sqlite:///{s.db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    return s, sessionmaker(bind=eng, autocommit=False, autoflush=False)


def _make_dataset(settings: Settings, name: str = "synth_ds") -> Path:
    ds = settings.data_dir / "datasets" / name
    for i in range(4):
        _make_img(ds / "train" / "normal" / f"tr_{i}.png", seed=10 + i, defect=False)
    for i in range(4):
        _make_img(ds / "val" / "normal" / f"vn_{i}.png", seed=100 + i, defect=False)
    for i in range(4):
        _make_img(ds / "val" / "anomaly" / f"va_{i}.png", seed=200 + i, defect=True)
        mask = np.zeros((64, 64), dtype=np.uint8)
        mask[20:40, 20:40] = 255
        gt = ds / "ground_truth" / "val"
        gt.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(gt / f"va_{i}.png"), mask)
    return ds


def test_recommendation_lifecycle_persistence_and_approval(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    s, factory = _make_settings(tmp_path)
    monkeypatch.setattr("aegis.services.recommendations.get_session_factory", lambda _p: factory)
    _make_dataset(s, "synth_ds")
    db = factory()

    # Invalid policy & unknown extractor
    with pytest.raises(ValueError, match="Unsupported policy"):
        create_recommendation_run(db, s, dataset_id="synth_ds", policy="bad_policy")
    with pytest.raises(ValueError, match="Unknown or unallowlisted"):
        create_recommendation_run(db, s, dataset_id="synth_ds", candidates=["bad_ext"])

    rec = create_recommendation_run(
        db,
        s,
        dataset_id="synth_ds",
        policy="balanced",
        candidates=["multiscale_texture_v1"],
        image_size=64,
        grid_size=8,
        max_memory_patches=64,
    )
    assert rec.status == "queued"

    # Duplicate active submission rejected
    with pytest.raises(RuntimeError, match="already queued/running"):
        create_recommendation_run(
            db,
            s,
            dataset_id="synth_ds",
            policy="balanced",
            candidates=["multiscale_texture_v1"],
            image_size=64,
            grid_size=8,
            max_memory_patches=64,
        )

    # Cannot approve before completion
    with pytest.raises(RuntimeError, match="Cannot approve"):
        approve_recommendation_run(db, s, rec.id)

    # Execute synchronously in test
    execute_recommendation_run(rec.id, s)
    db.refresh(rec)
    assert rec.status == "completed"
    assert rec.completed_candidates == 1

    if rec.recommendation_status == "recommended":
        approved = approve_recommendation_run(db, s, rec.id, notes="looks good")
        assert approved.review_state == "approved"
        assert approved.draft_model_id is not None
        draft = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.id == approved.draft_model_id).first()
        assert draft is not None
        assert draft.status == "draft"
        assert draft.is_active is False
    else:
        rejected = reject_recommendation_run(db, rec.id, notes="insufficient")
        assert rejected.review_state == "rejected"

    db.close()


def test_cancel_and_restart_interruption(tmp_path: Path):
    s, factory = _make_settings(tmp_path)
    _make_dataset(s, "synth_ds")
    db = factory()

    rec1 = create_recommendation_run(
        db, s, dataset_id="synth_ds", candidates=["multiscale_texture_v1"]
    )
    cancelled = cancel_recommendation_run(db, rec1.id)
    assert cancelled.status == "cancelled"

    rec2 = create_recommendation_run(
        db, s, dataset_id="synth_ds", candidates=["multiscale_texture_v1"]
    )
    count = mark_interrupted_recommendation_runs(db)
    assert count == 1
    db.refresh(rec2)
    assert rec2.status == "interrupted"
    db.close()


def test_recommendation_api_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    s, factory = _make_settings(tmp_path)
    _make_dataset(s, "synth_ds")
    monkeypatch.setattr("aegis.api.routes.get_settings", lambda: s)
    monkeypatch.setattr("aegis.api.routes.get_db", lambda: (yield from [factory()]))
    monkeypatch.setattr("aegis.services.recommendations.start_recommendation_background", lambda *_a, **_kw: None, raising=False)

    app = create_app()

    def _override_db():
        db_s = factory()
        try:
            yield db_s
        finally:
            db_s.close()

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    # List recommendations
    r = client.get("/api/v1/recommendations")
    assert r.status_code == 200
    assert isinstance(r.json(), list)

    # 404 on missing dataset
    r_miss = client.post("/api/v1/recommendations", json={"dataset_id": "missing_ds"})
    assert r_miss.status_code == 404

    # Export 404
    assert client.get("/api/v1/recommendations/nope/export").status_code == 404

    # Create & export
    db = factory()
    rec = RecommendationRun(
        dataset_id="synth_ds",
        policy="balanced",
        candidates_json=json.dumps(["multiscale_texture_v1"]),
        status="completed",
        recommendation_status="insufficient_performance",
        result_json=json.dumps({"status": "insufficient_performance", "candidates": []}),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    db.close()

    r_exp = client.get(f"/api/v1/recommendations/{rec.id}/export")
    assert r_exp.status_code == 200
    assert "aegis_recommendation_" in r_exp.headers.get("content-disposition", "")
