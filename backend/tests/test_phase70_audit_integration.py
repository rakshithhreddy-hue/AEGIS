"""Phase 70 persistent transactional audit-chain integration tests."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.db.models import AuditEventRecord, Base, ReferenceModelRecord
from aegis.services.audit import record_audit_event, verify_persisted_audit_chain
from aegis.services.models import activate_model, deactivate_model


def _make_file_session(db_path: Path):
    engine = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, future=True)()


def test_model_lifecycle_writes_verifiable_persistent_audit_chain(tmp_path: Path):
    db_file = tmp_path / "p70_audit.db"
    eng, db = _make_file_session(db_file)
    try:
        model = ReferenceModelRecord(
            id="p70_m1",
            name="pcb1_model",
            algorithm="patchcore_lite",
            feature_extractor="mobilenet_v3_small_v1",
            status="ready",
            is_active=False,
            config_json=json.dumps(
                {
                    "category": "visa_pcb1",
                    "dataset_fingerprint": "52bbcace",
                    "qualification_status": "RECOMMENDED_CANDIDATE",
                }
            ),
        )
        db.add(model)
        db.commit()

        activate_model(db, "p70_m1", target_category="visa_pcb1", target_dataset_fingerprint="52bbcace")
        deactivate_model(db, "p70_m1")

        # Verify rollback drops uncommitted audit event atomically.
        record_audit_event(
            db,
            event_type="rolled_back_action",
            record_id="p70_m1",
            outcome="should_not_persist",
        )
        db.rollback()
    finally:
        db.close()
        eng.dispose()

    # Restart against the same persistent file and verify chain integrity.
    eng2, db2 = _make_file_session(db_file)
    try:
        res = verify_persisted_audit_chain(db2)
        assert res["valid"] is True
        assert res["count"] == 2
        rows = db2.query(AuditEventRecord).order_by(AuditEventRecord.seq.asc()).all()
        assert [r.event_type for r in rows] == ["model_activated", "model_deactivated"]
        assert rows[0].actor == "LOCAL_UNAUTHENTICATED_OPERATOR"

        # Tamper with persisted row -> verification must detect it.
        rows[0].outcome = "tampered"
        db2.commit()
        bad = verify_persisted_audit_chain(db2)
        assert bad["valid"] is False
        assert bad["broken_index"] == 0
    finally:
        db2.close()
        eng2.dispose()
