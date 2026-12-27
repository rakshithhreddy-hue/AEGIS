"""Phase 72 Audit Ledger API integration tests against real FastAPI routes."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.db.models import Base
from aegis.db.session import get_db
from aegis.main import app


def test_audit_api_endpoints_empty_and_after_event(tmp_path):
    db_file = tmp_path / "p72_api_audit.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, future=True)

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        from aegis.services.audit import record_audit_event

        db = TestingSession()
        record_audit_event(
            db,
            event_type="model_activated",
            record_id="p72_m1",
            outcome="success",
            details={"category": "visa_pcb1"},
        )
        db.commit()
        db.close()

        client = TestClient(app)
        evts = client.get("/api/v1/audit/events?event_type=model_activated&limit=10")
        assert evts.status_code == 200
        body = evts.json()
        assert body["total"] == 1
        assert body["items"][0]["record_id"] == "p72_m1"

        ver = client.get("/api/v1/audit/verify")
        assert ver.status_code == 200
        assert ver.json()["valid"] is True
        assert ver.json()["count"] == 1

        cp = client.get("/api/v1/audit/checkpoint")
        assert cp.status_code == 200
        cp_body = cp.json()
        assert cp_body["head_seq"] == 0
        assert cp_body["integrity"]["valid"] is True
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
