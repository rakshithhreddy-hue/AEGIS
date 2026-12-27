"""Phase 71 operational audit ledger, checkpoint, and backup/rollback tests."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core.config import get_settings
from aegis.db.models import Base, RecommendationRun, ReferenceModelRecord
from aegis.services.audit import (
    export_audit_checkpoint,
    list_audit_events,
    verify_against_checkpoint,
    verify_persisted_audit_chain,
)
from aegis.services.models import activate_model, deactivate_model
from aegis.services.recommendations import approve_recommendation_run, reject_recommendation_run


def _open(db_path: Path):
    eng = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
    Base.metadata.create_all(eng)
    return eng, sessionmaker(bind=eng, future=True)()


def test_ledger_pagination_filters_and_checkpoint_rollback_detection(tmp_path: Path):
    db_file = tmp_path / "p71_live.db"
    older_bak = tmp_path / "p71_older_backup.db"
    settings = get_settings()

    eng, db = _open(db_file)
    try:
        r1 = RecommendationRun(
            id="p71_r1",
            dataset_id="visa_pcb1",
            dataset_fingerprint="52bbcace",
            policy="balanced",
            status="completed",
            recommendation_status="recommended",
            recommended_extractor="mobilenet_v3_small_v1",
            review_state="pending",
            config_json=json.dumps({"image_size": 512, "grid_size": 32, "max_memory_patches": 4096}),
        )
        r2 = RecommendationRun(
            id="p71_r2",
            dataset_id="visa_pcb2",
            dataset_fingerprint="b0775fdb",
            policy="balanced",
            status="completed",
            recommendation_status="insufficient_performance",
            recommended_extractor=None,
            review_state="pending",
            config_json=json.dumps({"image_size": 512, "grid_size": 32, "max_memory_patches": 4096}),
        )
        db.add_all([r1, r2])
        db.commit()

        with patch("aegis.services.recommendations.is_recommendation_stale", return_value=False):
            approved = approve_recommendation_run(db, settings, "p71_r1", notes="ok")
        draft_id = approved.draft_model_id
        reject_recommendation_run(db, "p71_r2", notes="pcb2 insufficient")

        # Snapshot older backup BEFORE activation/deactivation events.
        db.close()
        eng.dispose()
        shutil.copy2(db_file, older_bak)

        eng, db = _open(db_file)
        draft = db.query(ReferenceModelRecord).filter_by(id=draft_id).one()
        draft.status = "ready"
        db.commit()
        activate_model(db, draft.id, target_category="visa_pcb1", target_dataset_fingerprint="52bbcace")
        deactivate_model(db, draft.id)

        # Ledger listing, pagination & filtering.
        all_evts = list_audit_events(db, limit=10, offset=0)
        assert all_evts["total"] == 4
        assert [e["event_type"] for e in all_evts["items"]] == [
            "recommendation_approved",
            "recommendation_rejected",
            "model_activated",
            "model_deactivated",
        ]
        filtered = list_audit_events(db, event_type="recommendation_rejected")
        assert filtered["total"] == 1
        assert filtered["items"][0]["record_id"] == "p71_r2"

        # Export trusted checkpoint from the latest chain state.
        cp = export_audit_checkpoint(db)
        assert cp["integrity"]["valid"] is True
        assert cp["head_seq"] == 3
        assert (
            verify_against_checkpoint(
                db,
                expected_head_seq=cp["head_seq"],
                expected_head_hash=cp["head_hash"],
            )["valid"]
            is True
        )
    finally:
        db.close()
        eng.dispose()

    # Open older backup and verify it reports CHECKPOINT_MISMATCH (rollback detected!).
    eng_old, db_old = _open(older_bak)
    try:
        assert verify_persisted_audit_chain(db_old)["valid"] is True
        rb = verify_against_checkpoint(
            db_old,
            expected_head_seq=cp["head_seq"],
            expected_head_hash=cp["head_hash"],
        )
        assert rb["valid"] is False
        assert rb["status"] == "CHECKPOINT_MISMATCH"
    finally:
        db_old.close()
        eng_old.dispose()
