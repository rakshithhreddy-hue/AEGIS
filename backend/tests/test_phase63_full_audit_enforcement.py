"""Phase 63 full-path compatibility audit and ModelCache default-gate tests."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from aegis.core.config import get_settings
from aegis.db.models import ReferenceModelRecord
from aegis.engines.anomaly import AnomalyModelError
from aegis.services.models import ModelCache


@pytest.mark.parametrize(
    "status",
    ["INSUFFICIENT_PERFORMANCE", "INSUFFICIENT_EVIDENCE", "RESOURCE_EXCLUDED"],
)
def test_model_cache_blocks_unqualified_status_even_without_target_category(status: str):
    cache = ModelCache()
    settings = get_settings()
    rec = ReferenceModelRecord(
        id=f"m_{status}",
        name=f"blocked_{status}",
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        status="ready",
        artifact_path="models/nonexistent.pkl",
        config_json=json.dumps(
            {
                "category": "visa_pcb2",
                "qualification_status": status,
            }
        ),
    )
    with patch("aegis.services.models.BaseAnomalyDetector.load") as mock_load:
        with pytest.raises(AnomalyModelError, match=status):
            cache.get(rec, settings)
        mock_load.assert_not_called()
