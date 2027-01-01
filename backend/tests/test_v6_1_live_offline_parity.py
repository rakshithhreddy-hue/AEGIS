"""AEGIS V6.1 Permanent 20-Image Live-vs-Offline Inference Parity Regression Suite.

Verifies exact deterministic CPU parity between:
1. Offline authoritative pipeline (`run_authoritative_supervised_inspection`)
2. Live FastAPI backend upload endpoint (`POST /api/v1/inspections`)

Covers:
- HIST-01 (solder bridge), HIST-03 (burn), HIST-04 (solder void), HIST-05 (bent pin), HIST-07 (collage)
- Normal boards & historical FP examples (CHAL/SEAL/V6SEAL)
- Oxidation, missing component, physical damage, macro and oblique examples
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aegis.core.config import get_settings
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.unified_pipeline import (
    AUTHORITATIVE_PIPELINE_VERSION,
    UnifiedInspectionConfig,
    run_authoritative_supervised_inspection,
)
from aegis.main import create_app

ROOT = Path(__file__).resolve().parents[2]


def _collect_golden_20() -> list[tuple[str, str, Path]]:
    """Return 20 deterministic golden photographs spanning defects, normals, collages, macro & oblique."""
    items: list[tuple[str, str, Path]] = []
    hist_reg = ROOT / "docs/validation/complete_history/image_history_register_v3.json"
    if hist_reg.is_file():
        for rec in json.loads(hist_reg.read_text(encoding="utf-8")).get("records", []):
            hid = rec["image_id"]
            if hid in ("HIST-01", "HIST-02", "HIST-03", "HIST-04", "HIST-05", "HIST-07"):
                p = ROOT / rec["assets"]["original"]
                if p.is_file():
                    items.append((hid, "historical", p))

    for mf_rel, id_key, want_ids, tag in (
        (
            "data/datasets/external_challenge_v4/locked_challenge_manifest.json",
            "challenge_id",
            ("CHAL-01", "CHAL-06", "CHAL-10", "CHAL-14", "CHAL-21", "CHAL-25", "CHAL-32"),
            "chal",
        ),
        (
            "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json",
            "sealed_id",
            ("SEAL-01", "SEAL-07", "SEAL-10", "SEAL-14"),
            "seal",
        ),
        (
            "data/datasets/v6_sealed_challenge/v6_sealed_manifest.json",
            "v6_seal_id",
            ("V6SEAL-01", "V6SEAL-05", "V6SEAL-19"),
            "v6seal",
        ),
    ):
        mp = ROOT / mf_rel
        if not mp.is_file():
            continue
        by_id = {r[id_key]: r for r in json.loads(mp.read_text(encoding="utf-8")).get("records", [])}
        for wid in want_ids:
            if wid in by_id:
                p = ROOT / by_id[wid]["local_rel_path"]
                if p.is_file():
                    items.append((wid, f"{tag}:{by_id[wid]['verified_category']}", p))
    return items[:20]


def test_v6_1_twenty_image_live_offline_parity() -> None:
    settings = get_settings()
    v6_ckpt = settings.models_dir / "pcb_defect_detector_v6.pt"
    if not v6_ckpt.is_file():
        pytest.skip("pcb_defect_detector_v6.pt not present in this checkout")

    golden = _collect_golden_20()
    if len(golden) < 20:
        pytest.skip(f"Only {len(golden)} golden images available (need 20)")

    expected_sha = json.loads(v6_ckpt.with_suffix(".json").read_text(encoding="utf-8"))["checkpoint_sha256"]
    actual_sha = hashlib.sha256(v6_ckpt.read_bytes()).hexdigest()
    assert actual_sha == expected_sha

    app = create_app()
    client = TestClient(app)

    for gid, tag, path in golden:
        raw = path.read_bytes()
        raw_sha = hashlib.sha256(raw).hexdigest()
        _, rgb = decode_and_validate_image(raw, path.name, settings)

        # 1. Offline authoritative call
        off = run_authoritative_supervised_inspection(
            rgb,
            settings,
            raw_bytes=raw,
            config=UnifiedInspectionConfig(model_version="v6", overlay_opacity=0.45),
        )
        assert off is not None
        assert off.model_version == "pcb_defect_detector_v6"
        assert off.checkpoint_sha256 == expected_sha
        assert off.pipeline_version == AUTHORITATIVE_PIPELINE_VERSION

        # 2. Live FastAPI upload call with identical raw bytes
        resp = client.post(
            "/api/v1/inspections",
            files={"file": (path.name, raw, "image/jpeg")},
            data={"overlay_opacity": "0.45", "block_on_quality_fail": "false"},
        )
        assert resp.status_code == 201, f"{gid} ({tag}) HTTP {resp.status_code}: {resp.text}"
        live = resp.json()
        auth = live["provenance"]["authoritative_pipeline"]

        # Exact provenance & identity parity
        assert live["image_hash"] == raw_sha, f"{gid}: SHA mismatch"
        assert auth["model_version"] == off.model_version, f"{gid}: model_version mismatch"
        assert auth["checkpoint_sha256"] == off.checkpoint_sha256, f"{gid}: ckpt SHA mismatch"
        assert auth["pipeline_version"] == off.pipeline_version, f"{gid}: pipeline mismatch"
        assert auth["calibration"] == off.calibration, f"{gid}: calibration mismatch"
        assert auth["decision_policy"] == off.decision_policy, f"{gid}: policy mismatch"

        # Exact deterministic decision, score, area & region parity
        assert live["score_is_calibrated"] is True, f"{gid}: live score must be calibrated"
        assert live["anomaly_detected"] == off.anomaly_detected, f"{gid}: anomaly_detected mismatch"
        assert live["anomaly_score"] == pytest.approx(off.image_defect_probability, abs=1e-4), f"{gid}: score mismatch"
        assert live["threshold_used"] == pytest.approx(off.defect_prob_threshold, abs=1e-4), f"{gid}: thr mismatch"
        assert live["region_count"] == len(off.regions), f"{gid}: region_count mismatch"
        assert live["anomalous_area_ratio"] == pytest.approx(off.affected_area_pct / 100.0, abs=1e-4), f"{gid}: area mismatch"
        assert live["provenance"]["verdict"] == off.verdict, f"{gid}: verdict mismatch"
        assert [r["category_key"] for r in live["regions"]] == [r["category_key"] for r in off.regions], f"{gid}: classes mismatch"
        assert [(r["x"], r["y"], r["width"], r["height"]) for r in live["regions"]] == [
            (r["x"], r["y"], r["width"], r["height"]) for r in off.regions
        ], f"{gid}: bboxes mismatch"
