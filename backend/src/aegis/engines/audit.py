"""Tamper-evident hash-linked audit-event sequence for local AEGIS operations.

Note: A SHA-256 hash chain detects accidental corruption, modification, deletion,
or reordering of events, but is NOT absolutely immutable against an attacker with
unrestricted write access to the entire local database who rewrites the full chain.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

GENESIS_HASH = "0" * 64


def canonical_event_payload(event: dict[str, Any]) -> str:
    """Serialize an audit event payload deterministically (excluding `event_hash`)."""
    body = {k: v for k, v in event.items() if k != "event_hash"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_event_hash(prev_hash: str, event: dict[str, Any]) -> str:
    """Compute SHA-256 digest linking `prev_hash` to canonicalized event payload."""
    canonical = canonical_event_payload(event)
    raw = f"{prev_hash}:{canonical}".encode()
    return hashlib.sha256(raw).hexdigest()


def create_audit_event(
    *,
    seq: int,
    prev_hash: str,
    event_type: str,
    actor: str,
    record_id: str,
    outcome: str,
    details: dict[str, Any] | None = None,
    event_id: str | None = None,
    timestamp_utc: str | None = None,
) -> dict[str, Any]:
    """Create a single hash-linked audit event."""
    if seq < 0:
        raise ValueError("seq must be non-negative.")
    event: dict[str, Any] = {
        "event_id": event_id or uuid.uuid4().hex,
        "seq": int(seq),
        "prev_hash": str(prev_hash),
        "timestamp_utc": timestamp_utc or datetime.now(UTC).isoformat(),
        "event_type": str(event_type),
        "actor": str(actor),
        "record_id": str(record_id),
        "outcome": str(outcome),
        "details": details if isinstance(details, dict) else {},
    }
    event["event_hash"] = compute_event_hash(event["prev_hash"], event)
    return event


def append_audit_event(
    chain: list[dict[str, Any]],
    *,
    event_type: str,
    actor: str,
    record_id: str,
    outcome: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append a new hash-linked audit event to `chain` and return it."""
    if not chain:
        seq = 0
        prev_hash = GENESIS_HASH
    else:
        last = chain[-1]
        seq = int(last["seq"]) + 1
        prev_hash = str(last["event_hash"])
    evt = create_audit_event(
        seq=seq,
        prev_hash=prev_hash,
        event_type=event_type,
        actor=actor,
        record_id=record_id,
        outcome=outcome,
        details=details,
    )
    chain.append(evt)
    return evt


def verify_audit_chain(chain: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify monotonic sequence, prev_hash linkage, and SHA-256 digests."""
    if not chain:
        return {"valid": True, "count": 0, "broken_index": None, "reason": "Empty chain."}

    expected_prev = GENESIS_HASH
    for idx, evt in enumerate(chain):
        if int(evt.get("seq", -1)) != idx:
            return {
                "valid": False,
                "count": len(chain),
                "broken_index": idx,
                "reason": f"Sequence mismatch at index {idx}: expected {idx}, got {evt.get('seq')}.",
            }
        if str(evt.get("prev_hash", "")) != expected_prev:
            return {
                "valid": False,
                "count": len(chain),
                "broken_index": idx,
                "reason": f"Broken prev_hash linkage at index {idx}.",
            }
        expected_hash = compute_event_hash(expected_prev, evt)
        if str(evt.get("event_hash", "")) != expected_hash:
            return {
                "valid": False,
                "count": len(chain),
                "broken_index": idx,
                "reason": f"Hash mismatch at index {idx} (event payload modified).",
            }
        expected_prev = expected_hash

    return {"valid": True, "count": len(chain), "broken_index": None, "reason": "Chain intact."}
