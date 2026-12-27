"""Phase 60 category-aware model compatibility and qualification tests."""

from __future__ import annotations

from aegis.engines.compatibility import (
    check_model_dataset_compatibility,
    extract_model_category_info,
)


def test_legacy_model_without_category_is_unverified():
    res = check_model_dataset_compatibility({}, target_category="visa_pcb1")
    assert res["compatible"] is False
    assert res["status"] == "LEGACY_UNVERIFIED"
    assert res["review_required"] is True


def test_cross_category_model_reuse_is_blocked():
    pcb1_cfg = {
        "category": "visa_pcb1",
        "dataset_fingerprint": "aaa111",
        "qualification_status": "RECOMMENDED_CANDIDATE",
    }
    res_pcb2 = check_model_dataset_compatibility(pcb1_cfg, target_category="visa_pcb2")
    assert res_pcb2["compatible"] is False
    assert res_pcb2["status"] == "CATEGORY_INCOMPATIBLE"
    assert res_pcb2["review_required"] is True

    res_candle = check_model_dataset_compatibility(pcb1_cfg, target_category="visa_candle")
    assert res_candle["compatible"] is False
    assert res_candle["status"] == "CATEGORY_INCOMPATIBLE"


def test_pcb2_insufficient_performance_remains_blocked():
    pcb2_cfg = {
        "category": "visa_pcb2",
        "dataset_fingerprint": "bbb222",
        "qualification_status": "INSUFFICIENT_PERFORMANCE",
    }
    res = check_model_dataset_compatibility(pcb2_cfg, target_category="visa_pcb2")
    assert res["compatible"] is False
    assert res["status"] == "INSUFFICIENT_PERFORMANCE"
    assert res["review_required"] is True


def test_stale_dataset_fingerprint_is_flagged():
    cfg = {
        "category": "visa_candle",
        "dataset_fingerprint": "old_fp",
        "qualification_status": "RECOMMENDED_CANDIDATE",
    }
    res = check_model_dataset_compatibility(
        cfg, target_category="visa_candle", target_dataset_fingerprint="new_fp"
    )
    assert res["compatible"] is False
    assert res["status"] == "LEGACY_UNVERIFIED"
    assert res["review_required"] is True


def test_matching_category_and_fingerprint_is_compatible():
    cfg = {
        "category": "visa_candle",
        "dataset_fingerprint": "9cfd4c53",
        "qualification_status": "RECOMMENDED_CANDIDATE",
        "feature_extractor": "mobilenet_v3_small_v1",
        "score_is_calibrated": False,
    }
    res = check_model_dataset_compatibility(
        cfg, target_category="visa_candle", target_dataset_fingerprint="9cfd4c53"
    )
    assert res["compatible"] is True
    assert res["status"] == "RECOMMENDED_CANDIDATE"
    assert res["review_required"] is False
    info = extract_model_category_info(cfg)
    assert info["feature_extractor"] == "mobilenet_v3_small_v1"
    assert info["score_is_calibrated"] is False
