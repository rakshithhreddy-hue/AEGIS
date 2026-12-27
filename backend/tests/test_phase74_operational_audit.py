"""Phase 74 persistent human-review audit event integration tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.db.models import Base, InspectionRecord
from aegis.db.session import get_db
from aegis.main import app


def test_human_review_writes_atomic_audit_event_and_preserves_ai_result(tmp_path):
    db_file = tmp_path / "p74_review_audit.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, future=True)

    db = TestingSession()
    insp = InspectionRecord(
        id="p74_insp_01",
        original_filename="sample.png",
        stored_filename="sample.png",
        image_hash="abc123",
        content_type="image/png",
        width=64,
        height=64,
        file_size_bytes=1234,
        status="completed",
        reliability_state="anomalous",
        review_required=True,
        anomaly_detected=True,
        anomaly_score=3.42,
        threshold_used=2.98,
    )
    db.add(insp)
    db.commit()
    db.close()

    def _override_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        resp = client.patch(
            "/api/v1/inspections/p74_insp_01/review",
            json={"human_decision": "confirmed_anomaly", "review_notes": "verified scratch"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["human_decision"] == "confirmed_anomaly"
        assert body["anomaly_detected"] is True
        assert body["anomaly_score"] == 3.42

        evts = client.get("/api/v1/audit/events?event_type=inspection_reviewed")
        assert evts.status_code == 200
        items = evts.json()["items"]
        assert len(items) == 1
        assert items[0]["record_id"] == "p74_insp_01"
        assert items[0]["actor"] == "LOCAL_UNAUTHENTICATED_OPERATOR"
        assert items[0]["details"]["previous_decision"] == ""
        assert items[0]["details"]["original_anomaly_detected"] is True

        ver = client.get("/api/v1/audit/verify")
        assert ver.status_code == 200
        assert ver.json()["valid"] is True
        assert ver.json()["count"] == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
