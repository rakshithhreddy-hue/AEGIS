"""Phase 67 persistent-file SQLite runtime, restart recovery, and backup parity test."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core.config import get_settings
from aegis.db.models import Base, RecommendationRun, ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError
from aegis.services.models import ModelCache, activate_model
from aegis.services.recommendations import approve_recommendation_run


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_persistent_sqlite_restart_recovery_enforcement_and_backup(tmp_path: Path):
    db_file = tmp_path / "phase67_persistent.db"
    backup_file = tmp_path / "phase67_backup.db"
    settings = get_settings()

    # --- Session 1: persist recommendation, approve draft, activate, add pcb2 blocked model ---
    eng1 = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(eng1)
    s1 = sessionmaker(bind=eng1, future=True)()
    try:
        run = RecommendationRun(
            id="p67_rec_pcb1",
            dataset_id="visa_pcb1",
            dataset_fingerprint="52bbcace",
            policy="balanced",
            status="completed",
            recommendation_status="recommended",
            recommended_extractor="mobilenet_v3_small_v1",
            review_state="pending",
            config_json=json.dumps({"image_size": 512, "grid_size": 32, "max_memory_patches": 4096}),
        )
        s1.add(run)
        s1.commit()

        with patch("aegis.services.recommendations.is_recommendation_stale", return_value=False):
            approved = approve_recommendation_run(s1, settings, "p67_rec_pcb1", notes="p67")
        draft_id = approved.draft_model_id
        assert draft_id is not None

        draft = s1.query(ReferenceModelRecord).filter_by(id=draft_id).one()
        draft.status = "ready"
        draft.artifact_path = "models/nonexistent.pkl"
        s1.commit()

        activated = activate_model(s1, draft_id, target_category="visa_pcb1", target_dataset_fingerprint="52bbcace")
        assert activated.is_active is True

        pcb2_bad = ReferenceModelRecord(
            id="p67_pcb2_bad",
            name="p67_pcb2_insufficient",
            algorithm="patchcore_lite",
            feature_extractor="multiscale_texture_v1",
            status="ready",
            is_active=False,
            artifact_path="models/nonexistent.pkl",
            config_json=json.dumps(
                {
                    "category": "visa_pcb2",
                    "dataset_fingerprint": "b0775fdb",
                    "qualification_status": "INSUFFICIENT_PERFORMANCE",
                }
            ),
        )
        s1.add(pcb2_bad)
        s1.commit()
    finally:
        s1.close()
        eng1.dispose()

    # --- Backup & SHA-256 parity verification ---
    shutil.copy2(db_file, backup_file)
    assert _sha256(db_file) == _sha256(backup_file)
    conn_bak = sqlite3.connect(f"file:{backup_file.as_posix()}?mode=ro", uri=True)
    assert conn_bak.execute("PRAGMA integrity_check;").fetchall() == [("ok",)]
    assert conn_bak.execute("PRAGMA foreign_key_check;").fetchall() == []
    conn_bak.close()

    # --- Session 2: simulated restart against persistent DB file ---
    eng2 = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    s2 = sessionmaker(bind=eng2, future=True)()
    try:
        persisted_active = s2.query(ReferenceModelRecord).filter_by(id=draft_id).one()
        assert persisted_active.is_active is True
        cfg = json.loads(persisted_active.config_json)
        assert cfg["category"] == "visa_pcb1"
        assert cfg["dataset_fingerprint"] == "52bbcace"

        # Activating pcb2 INSUFFICIENT_PERFORMANCE after restart must fail & preserve pcb1 active.
        with pytest.raises(AnomalyModelError, match="INSUFFICIENT_PERFORMANCE"):
            activate_model(s2, "p67_pcb2_bad")
        s2.refresh(persisted_active)
        assert persisted_active.is_active is True

        # Loading pcb2 after restart must fail before BaseAnomalyDetector.load().
        pcb2_rec = s2.query(ReferenceModelRecord).filter_by(id="p67_pcb2_bad").one()
        cache = ModelCache()
        with patch("aegis.services.models.BaseAnomalyDetector.load") as mock_load:
            with pytest.raises(AnomalyModelError, match="INSUFFICIENT_PERFORMANCE"):
                cache.get(pcb2_rec, settings)
            mock_load.assert_not_called()
    finally:
        s2.close()
        eng2.dispose()
