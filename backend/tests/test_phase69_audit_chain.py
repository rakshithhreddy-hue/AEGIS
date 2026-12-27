"""Phase 69 tamper-evident audit-event chain tests."""

from __future__ import annotations

import copy

from aegis.engines.audit import append_audit_event, verify_audit_chain


def _build_chain() -> list[dict]:
    chain: list[dict] = []
    append_audit_event(
        chain,
        event_type="model_activated",
        actor="operator_1",
        record_id="pcb1_v1",
        outcome="success",
        details={"category": "visa_pcb1"},
    )
    append_audit_event(
        chain,
        event_type="inspection_reviewed",
        actor="operator_1",
        record_id="insp_001",
        outcome="confirmed_anomaly",
        details={"notes": "verified scratch"},
    )
    append_audit_event(
        chain,
        event_type="activation_blocked",
        actor="system",
        record_id="pcb2_bad",
        outcome="denied",
        details={"status": "INSUFFICIENT_PERFORMANCE"},
    )
    return chain


def test_valid_audit_chain_passes():
    chain = _build_chain()
    res = verify_audit_chain(chain)
    assert res["valid"] is True
    assert res["count"] == 3
    assert res["broken_index"] is None


def test_modified_event_payload_is_detected():
    chain = copy.deepcopy(_build_chain())
    chain[1]["outcome"] = "approved_normal"
    res = verify_audit_chain(chain)
    assert res["valid"] is False
    assert res["broken_index"] == 1
    assert "Hash mismatch" in res["reason"]


def test_deleted_or_reordered_event_is_detected():
    chain_del = copy.deepcopy(_build_chain())
    del chain_del[1]
    res_del = verify_audit_chain(chain_del)
    assert res_del["valid"] is False
    assert res_del["broken_index"] == 1

    chain_swap = copy.deepcopy(_build_chain())
    chain_swap[0], chain_swap[1] = chain_swap[1], chain_swap[0]
    res_swap = verify_audit_chain(chain_swap)
    assert res_swap["valid"] is False
    assert res_swap["broken_index"] == 0
