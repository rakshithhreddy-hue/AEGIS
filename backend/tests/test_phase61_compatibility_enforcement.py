"""Phase 61 production integration tests for category-aware compatibility enforcement."""

from __future__ import annotations

import json

from aegis.db.models import ReferenceModelRecord
from aegis.services.models import verify_model_compatibility


def test_verify_model_compatibility_handles_malformed_json_as_legacy_unverified():
    rec = ReferenceModelRecord(
        name="broken_json_model",
        algorithm="patchcore_lite",
        feature_extractor="mobilenet_v3_small_v1",
        config_json="{not-valid-json",
    )
    res = verify_model_compatibility(rec, target_category="visa_pcb1")
    assert res["compatible"] is False
    assert res["status"] == "LEGACY_UNVERIFIED"
    assert res["review_required"] is True


def test_verify_model_compatibility_blocks_cross_category_and_pcb2_insufficient():
    pcb1_rec = ReferenceModelRecord(
        name="pcb1_mobilenet",
        algorithm="patchcore_lite",
        feature_extractor="mobilenet_v3_small_v1",
        config_json=json.dumps(
            {
                "category": "visa_pcb1",
                "dataset_fingerprint": "52bbcace",
                "qualification_status": "RECOMMENDED_CANDIDATE",
            }
        ),
    )
    assert verify_model_compatibility(pcb1_rec, "visa_pcb1", "52bbcace")["compatible"] is True
    cross = verify_model_compatibility(pcb1_rec, "visa_candle")
    assert cross["compatible"] is False
    assert cross["status"] == "CATEGORY_INCOMPATIBLE"

    pcb2_rec = ReferenceModelRecord(
        name="pcb2_candidate",
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        config_json=json.dumps(
            {
                "category": "visa_pcb2",
                "dataset_fingerprint": "b0775fdb",
                "qualification_status": "INSUFFICIENT_PERFORMANCE",
            }
        ),
    )
    pcb2_check = verify_model_compatibility(pcb2_rec, "visa_pcb2", "b0775fdb")
    assert pcb2_check["compatible"] is False
    assert pcb2_check["status"] == "INSUFFICIENT_PERFORMANCE"
    assert pcb2_check["review_required"] is True
