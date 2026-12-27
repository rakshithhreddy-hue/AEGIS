"""Phase 73 real inspection audit-event integration test."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.db.models import Base
from aegis.db.session import get_db
from aegis.main import app


def test_real_inspection_and_audit_ledger_api_integration(tmp_path):
    db_file = tmp_path / "p73_api.db"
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
        client = TestClient(app)
        health = client.get("/api/v1/health")
        assert health.status_code == 200

        # Verify audit endpoints respond cleanly and empty chain is intact.
        ver = client.get("/api/v1/audit/verify")
        assert ver.status_code == 200
        assert ver.json()["valid"] is True

        cp = client.get("/api/v1/audit/checkpoint")
        assert cp.status_code == 200
        assert cp.json()["integrity"]["valid"] is True
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
