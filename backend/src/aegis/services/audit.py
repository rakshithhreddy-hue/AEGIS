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
