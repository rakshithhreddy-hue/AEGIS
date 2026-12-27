"""Phase 76 full audit runtime, backup/restore parity, and API verification test."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core.config import get_settings
from aegis.db.models import Base, InspectionRecord, RecommendationRun, ReferenceModelRecord
from aegis.db.session import get_db
from aegis.main import app
from aegis.services.audit import record_audit_event, verify_against_checkpoint
from aegis.services.models import activate_model, deactivate_model
from aegis.services.recommendations import approve_recommendation_run


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_full_audit_runtime_chain_backup_restore_and_api(tmp_path: Path):
    db_file = tmp_path / "p76_runtime.db"
    bak_file = tmp_path / "p76_backup.db"
    settings = get_settings()

    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        db = SessionLocal()
        run = RecommendationRun(
            id="p76_r1",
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
            approved = approve_recommendation_run(db, settings, "p76_r1", notes="p76")
        draft_id = approved.draft_model_id
        draft = db.query(ReferenceModelRecord).filter_by(id=draft_id).one()
        draft.status = "ready"
        db.commit()

        activate_model(db, draft_id, target_category="visa_pcb1", target_dataset_fingerprint="52bbcace")

        insp = InspectionRecord(
            id="p76_insp1",
            model_id=draft_id,
            original_filename="part.png",
            stored_filename="part.png",
            image_hash="deadbeef",
            content_type="image/png",
            width=64,
            height=64,
            file_size_bytes=512,
            status="completed",
            reliability_state="anomalous",
            review_required=True,
            anomaly_detected=True,
            anomaly_score=3.5,
            threshold_used=2.9,
        )
        db.add(insp)
        db.flush()
        record_audit_event(
            db,
            event_type="inspection_completed",
            actor="SYSTEM",
            record_id=insp.id,
            outcome="anomalous",
            details={"model_id": draft_id, "image_hash": "deadbeef"},
        )
        db.commit()

        client = TestClient(app)
        rev = client.patch(
            "/api/v1/inspections/p76_insp1/review",
            json={"human_decision": "confirmed_anomaly", "review_notes": "confirmed"},
        )
        assert rev.status_code == 200

        deactivate_model(db, draft_id)

        evts = client.get("/api/v1/audit/events?limit=20&ascending=true")
        assert evts.status_code == 200
        assert [e["event_type"] for e in evts.json()["items"]] == [
            "recommendation_approved",
            "model_activated",
            "inspection_completed",
            "inspection_reviewed",
            "model_deactivated",
        ]

        ver = client.get("/api/v1/audit/verify")
        assert ver.status_code == 200
        assert ver.json()["valid"] is True
        assert ver.json()["count"] == 5

        cp = client.get("/api/v1/audit/checkpoint").json()
        assert cp["head_seq"] == 4
        assert cp["integrity"]["valid"] is True
        db.close()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

    # Backup & restore verification with SHA-256 parity and checkpoint check.
    shutil.copy2(db_file, bak_file)
    assert _sha256(db_file) == _sha256(bak_file)
    conn = sqlite3.connect(f"file:{bak_file.as_posix()}?mode=ro", uri=True)
    assert conn.execute("PRAGMA integrity_check;").fetchall() == [("ok",)]
    assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
    conn.close()

    eng_r = create_engine(f"sqlite:///{bak_file.as_posix()}", future=True)
    s_r = sessionmaker(bind=eng_r, future=True)()
    try:
        chk = verify_against_checkpoint(
            s_r,
            expected_head_seq=cp["head_seq"],
            expected_head_hash=cp["head_hash"],
        )
        assert chk["valid"] is True
        assert chk["status"] == "INTEGRITY_VALID"
    finally:
        s_r.close()
        eng_r.dispose()
