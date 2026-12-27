"""Phase 62 end-to-end model compatibility enforcement and gating tests."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core.config import get_settings
from aegis.db.models import Base, ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError
from aegis.services.models import ModelCache, activate_model


def _make_session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, future=True)()


def test_model_cache_blocks_incompatible_before_artifact_load():
    cache = ModelCache()
    settings = get_settings()
    rec = ReferenceModelRecord(
        id="m1",
        name="pcb1_model",
        algorithm="patchcore_lite",
        feature_extractor="mobilenet_v3_small_v1",
        status="ready",
        artifact_path="models/nonexistent.pkl",
        config_json=json.dumps(
            {
                "category": "visa_pcb1",
                "dataset_fingerprint": "fp1",
                "qualification_status": "RECOMMENDED_CANDIDATE",
            }
        ),
    )
    with patch("aegis.services.models.BaseAnomalyDetector.load") as mock_load:
        with pytest.raises(AnomalyModelError, match="CATEGORY_INCOMPATIBLE"):
            cache.get(rec, settings, target_category="visa_candle")
        mock_load.assert_not_called()

    with patch("aegis.services.models.BaseAnomalyDetector.load") as mock_load:
        with pytest.raises(AnomalyModelError, match="LEGACY_UNVERIFIED"):
            cache.get(rec, settings, target_category="visa_pcb1", target_dataset_fingerprint="fp2")
        mock_load.assert_not_called()


def test_activate_model_blocks_insufficient_performance_and_preserves_active():
    db = _make_session()
    active_pcb1 = ReferenceModelRecord(
        id="active1",
        name="pcb1_active",
        algorithm="patchcore_lite",
        feature_extractor="mobilenet_v3_small_v1",
        status="ready",
        is_active=True,
        config_json=json.dumps(
            {
                "category": "visa_pcb1",
                "dataset_fingerprint": "fp1",
                "qualification_status": "RECOMMENDED_CANDIDATE",
            }
        ),
    )
    pcb2_bad = ReferenceModelRecord(
        id="pcb2bad",
        name="pcb2_insufficient",
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        status="ready",
        is_active=False,
        config_json=json.dumps(
            {
                "category": "visa_pcb2",
                "dataset_fingerprint": "fp2",
                "qualification_status": "INSUFFICIENT_PERFORMANCE",
            }
        ),
    )
    db.add_all([active_pcb1, pcb2_bad])
    db.commit()

    with pytest.raises(AnomalyModelError, match="INSUFFICIENT_PERFORMANCE"):
        activate_model(db, "pcb2bad")

    # Verify original active model was NOT cleared
    db.refresh(active_pcb1)
    db.refresh(pcb2_bad)
    assert active_pcb1.is_active is True
    assert pcb2_bad.is_active is False


def test_activate_model_blocks_cross_category_and_preserves_active():
    db = _make_session()
    active = ReferenceModelRecord(
        id="a1",
        name="candle_active",
        algorithm="patchcore_lite",
        feature_extractor="mobilenet_v3_small_v1",
        status="ready",
        is_active=True,
        config_json=json.dumps(
            {
                "category": "visa_candle",
                "qualification_status": "RECOMMENDED_CANDIDATE",
            }
        ),
    )
    pcb1 = ReferenceModelRecord(
        id="p1",
        name="pcb1_ready",
        algorithm="patchcore_lite",
        feature_extractor="mobilenet_v3_small_v1",
        status="ready",
        is_active=False,
        config_json=json.dumps(
            {
                "category": "visa_pcb1",
                "qualification_status": "RECOMMENDED_CANDIDATE",
            }
        ),
    )
    db.add_all([active, pcb1])
    db.commit()

    with pytest.raises(AnomalyModelError, match="CATEGORY_INCOMPATIBLE"):
        activate_model(db, "p1", target_category="visa_candle")

    db.refresh(active)
    db.refresh(pcb1)
    assert active.is_active is True
    assert pcb1.is_active is False
