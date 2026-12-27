"""Persistent transactional audit-event recording and verification service."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from aegis.db.models import AuditEventRecord
from aegis.engines.audit import GENESIS_HASH, create_audit_event, verify_audit_chain


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    actor: str = "LOCAL_UNAUTHENTICATED_OPERATOR",
    record_id: str,
    outcome: str,
    details: dict[str, Any] | None = None,
) -> AuditEventRecord:
    """Append a hash-linked audit event to the caller's active SQLAlchemy transaction.

    Intentionally does NOT call `db.commit()` so the audit event commits or rolls back
    atomically with the underlying business state change.
    """
    last = db.query(AuditEventRecord).order_by(AuditEventRecord.seq.desc()).first()
    if last is None:
        seq = 0
        prev_hash = GENESIS_HASH
    else:
        seq = int(last.seq) + 1
        prev_hash = str(last.event_hash)

    evt = create_audit_event(
        seq=seq,
        prev_hash=prev_hash,
        event_type=event_type,
        actor=actor,
        record_id=record_id,
        outcome=outcome,
        details=details,
    )
    row = AuditEventRecord(
        event_id=evt["event_id"],
        seq=evt["seq"],
        prev_hash=evt["prev_hash"],
        event_hash=evt["event_hash"],
        timestamp_utc=evt["timestamp_utc"],
        event_type=evt["event_type"],
        actor=evt["actor"],
        record_id=evt["record_id"],
        outcome=evt["outcome"],
        details_json=json.dumps(evt["details"], sort_keys=True, separators=(",", ":")),
    )
    db.add(row)
    return row


def verify_persisted_audit_chain(db: Session) -> dict[str, Any]:
    """Load persisted audit events in sequence order and verify hash-chain integrity."""
    rows = db.query(AuditEventRecord).order_by(AuditEventRecord.seq.asc()).all()
    chain = [
        {
            "event_id": r.event_id,
            "seq": r.seq,
            "prev_hash": r.prev_hash,
            "event_hash": r.event_hash,
            "timestamp_utc": r.timestamp_utc,
            "event_type": r.event_type,
            "actor": r.actor,
            "record_id": r.record_id,
            "outcome": r.outcome,
            "details": json.loads(r.details_json or "{}"),
        }
        for r in rows
    ]
    return verify_audit_chain(chain)


def list_audit_events(
    db: Session,
    *,
    limit: int = 50,
    offset: int = 0,
    event_type: str | None = None,
    outcome: str | None = None,
    actor: str | None = None,
    record_id: str | None = None,
    ascending: bool = True,
) -> dict[str, Any]:
    """Return paginated, filtered audit events ordered stably by sequence."""
    safe_limit = max(1, min(int(limit), 500))
    safe_offset = max(0, int(offset))
    q = db.query(AuditEventRecord)
    if event_type:
        q = q.filter(AuditEventRecord.event_type == event_type)
    if outcome:
        q = q.filter(AuditEventRecord.outcome == outcome)
    if actor:
        q = q.filter(AuditEventRecord.actor == actor)
    if record_id:
        q = q.filter(AuditEventRecord.record_id == record_id)
    total = q.count()
    order_col = AuditEventRecord.seq.asc() if ascending else AuditEventRecord.seq.desc()
    rows = q.order_by(order_col).offset(safe_offset).limit(safe_limit).all()
    items = [
        {
            "event_id": r.event_id,
            "seq": r.seq,
            "prev_hash": r.prev_hash,
            "event_hash": r.event_hash,
            "timestamp_utc": r.timestamp_utc,
            "event_type": r.event_type,
            "actor": r.actor,
            "record_id": r.record_id,
            "outcome": r.outcome,
            "details": json.loads(r.details_json or "{}"),
        }
        for r in rows
    ]
    return {
        "total": total,
        "limit": safe_limit,
        "offset": safe_offset,
        "items": items,
    }


def export_audit_checkpoint(db: Session) -> dict[str, Any]:
    """Export the current audit-chain head checkpoint for backup/independent verification."""
    integrity = verify_persisted_audit_chain(db)
    last = db.query(AuditEventRecord).order_by(AuditEventRecord.seq.desc()).first()
    if last is None:
        return {
            "schema_version": 1,
            "count": 0,
            "head_seq": None,
            "head_hash": GENESIS_HASH,
            "integrity": integrity,
        }
    return {
        "schema_version": 1,
        "count": integrity["count"],
        "head_seq": int(last.seq),
        "head_hash": str(last.event_hash),
        "integrity": integrity,
    }


def verify_against_checkpoint(
    db: Session,
    *,
    expected_head_seq: int,
    expected_head_hash: str,
) -> dict[str, Any]:
    """Verify the persisted chain and detect rollback/tail-truncation vs a trusted checkpoint."""
    integrity = verify_persisted_audit_chain(db)
    if not integrity["valid"]:
        return {
            "status": "CHAIN_LINK_FAILURE",
            "valid": False,
            "integrity": integrity,
            "reason": integrity["reason"],
        }
    row = (
        db.query(AuditEventRecord)
        .filter(AuditEventRecord.seq == int(expected_head_seq))
        .first()
    )
    if row is None:
        return {
            "status": "CHECKPOINT_MISMATCH",
            "valid": False,
            "integrity": integrity,
            "reason": (
                f"Expected checkpoint seq={expected_head_seq} not found "
                "(possible tail truncation or rollback)."
            ),
        }
    if str(row.event_hash) != str(expected_head_hash):
        return {
            "status": "CHECKPOINT_MISMATCH",
            "valid": False,
            "integrity": integrity,
            "reason": f"Hash mismatch at checkpoint seq={expected_head_seq}.",
        }
    return {
        "status": "INTEGRITY_VALID",
        "valid": True,
        "integrity": integrity,
        "reason": f"Chain matches trusted checkpoint at seq={expected_head_seq}.",
    }
