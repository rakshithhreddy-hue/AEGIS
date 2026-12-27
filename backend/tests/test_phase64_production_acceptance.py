"""Phase 64 production acceptance tests: cache-hit gating and stale-state blocking."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from aegis.core.config import get_settings
from aegis.db.models import ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError
from aegis.services.models import ModelCache


def test_cache_hit_allows_compatible_and_blocks_incompatible_and_stale():
    cache = ModelCache()
    settings = get_settings()
    sentinel = MagicMock(name="cached_detector")
    cache._cached_id = "pcb1_cached"
    cache._cached_model = sentinel

    rec = ReferenceModelRecord(
        id="pcb1_cached",
        name="pcb1_model",
        algorithm="patchcore_lite",
        feature_extractor="mobilenet_v3_small_v1",
        status="ready",
        artifact_path="models/nonexistent.pkl",
        config_json=json.dumps(
            {
                "category": "visa_pcb1",
                "dataset_fingerprint": "fp_v1",
                "qualification_status": "RECOMMENDED_CANDIDATE",
            }
        ),
    )

    with patch("aegis.services.models.BaseAnomalyDetector.load") as mock_load:
        # 1. Compatible cache hit succeeds and never reloads from disk.
        got = cache.get(rec, settings, target_category="visa_pcb1", target_dataset_fingerprint="fp_v1")
        assert got is sentinel
        mock_load.assert_not_called()

        # 2. Cross-category request on the SAME cached model is blocked.
        with pytest.raises(AnomalyModelError, match="CATEGORY_INCOMPATIBLE"):
            cache.get(rec, settings, target_category="visa_candle")

        # 3. Stale dataset fingerprint on the SAME cached model is blocked.
        with pytest.raises(AnomalyModelError, match="LEGACY_UNVERIFIED"):
            cache.get(rec, settings, target_category="visa_pcb1", target_dataset_fingerprint="fp_v2")

        # 4. If qualification status changes to INSUFFICIENT_PERFORMANCE, cache hit is blocked.
        rec.config_json = json.dumps(
            {
                "category": "visa_pcb1",
                "dataset_fingerprint": "fp_v1",
                "qualification_status": "INSUFFICIENT_PERFORMANCE",
            }
        )
        with pytest.raises(AnomalyModelError, match="INSUFFICIENT_PERFORMANCE"):
            cache.get(rec, settings)

        mock_load.assert_not_called()
