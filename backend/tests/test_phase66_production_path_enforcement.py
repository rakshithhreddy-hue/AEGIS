"""Phase 66 production path enforcement integration tests (real SQLite + services)."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core.config import get_settings
from aegis.db.models import Base, RecommendationRun, ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError
from aegis.services.models import ModelCache, activate_model
from aegis.services.recommendations import approve_recommendation_run


def _make_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


def test_pcb2_insufficient_performance_recommendation_cannot_be_approved():
    db = _make_session()
    settings = get_settings()
    run = RecommendationRun(
        id="rec_pcb2_bad",
        dataset_id="visa_pcb2",
        dataset_fingerprint="b0775fdb",
        policy="balanced",
        status="completed",
        recommendation_status="insufficient_performance",
        recommended_extractor=None,
        review_state="pending",
        config_json=json.dumps({"image_size": 512, "grid_size": 32, "max_memory_patches": 4096}),
    )
    db.add(run)
    db.commit()

    with pytest.raises(RuntimeError, match="no candidate was recommended"):
        approve_recommendation_run(db, settings, "rec_pcb2_bad")

    assert db.query(ReferenceModelRecord).count() == 0


def test_approved_recommendation_persists_provenance_and_blocks_mutated_execution():
    db = _make_session()
    settings = get_settings()
    run = RecommendationRun(
        id="rec_pcb1_ok",
        dataset_id="visa_pcb1",
        dataset_fingerprint="52bbcace",
        policy="balanced",
        status="completed",
        recommendation_status="recommended",
        recommended_extractor="mobilenet_v3_small_v1",
        review_state="pending",
        config_json=json.dumps({"image_size": 512, "grid_size": 32, "max_memory_patches": 4096}),
    )
    db.add(run)
    db.commit()

    with patch("aegis.services.recommendations.is_recommendation_stale", return_value=False):
        approved = approve_recommendation_run(db, settings, "rec_pcb1_ok", notes="Phase 66 test")

    assert approved.review_state == "approved"
    assert approved.draft_model_id is not None

    draft = db.query(ReferenceModelRecord).filter_by(id=approved.draft_model_id).one()
    assert draft.is_active is False
    cfg = json.loads(draft.config_json)
    assert cfg["category"] == "visa_pcb1"
    assert cfg["dataset_fingerprint"] == "52bbcace"
    assert cfg["qualification_status"] == "RECOMMENDED_CANDIDATE"
    assert cfg["feature_extractor"] == "mobilenet_v3_small_v1"

    # Simulate qualification degradation after approval -> both activation and cache load fail.
    draft.status = "ready"
    draft.artifact_path = "models/nonexistent.pkl"
    cfg["qualification_status"] = "INSUFFICIENT_PERFORMANCE"
    draft.config_json = json.dumps(cfg)
    db.commit()

    with pytest.raises(AnomalyModelError, match="INSUFFICIENT_PERFORMANCE"):
        activate_model(db, draft.id)

    cache = ModelCache()
    with patch("aegis.services.models.BaseAnomalyDetector.load") as mock_load:
        with pytest.raises(AnomalyModelError, match="INSUFFICIENT_PERFORMANCE"):
            cache.get(draft, settings)
        mock_load.assert_not_called()
