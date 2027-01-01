"""Regression tests for Industrial Inspection Reliability Overhaul (E1-E6 gates)."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from aegis.core import config as config_mod
from aegis.core.config import get_settings
from aegis.db import session as session_mod
from aegis.db.session import get_session_factory, init_db
from aegis.engines.reliability import detect_markup_contamination
from aegis.engines.spatial import generate_spatial_evidence
from aegis.services.inspection import run_inspection
from aegis.services.models import activate_model, train_reference_model


def _make_pcb_like_png(seed: int, size: tuple[int, int] = (320, 240), defect: bool = False, arrow: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    w, h = size
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:, :] = (18, 78, 42)  # green solder mask
    # Deterministic pads and traces
    for x in range(30, w - 30, 45):
        cv2.rectangle(img, (x, 40), (x + 18, 60), (195, 198, 204), -1)
        cv2.line(img, (x + 9, 60), (x + 9, h - 40), (35, 120, 62), 2)
    noise = rng.integers(-6, 7, size=img.shape, dtype=np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    if defect:
        cv2.circle(img, (w // 2, h // 2), 14, (15, 12, 10), -1)
        cv2.circle(img, (w // 2, h // 2), 18, (225, 175, 120), 2)
    if arrow:
        cv2.arrowedLine(img, (w - 40, h // 2), (w // 2 + 20, h // 2), (255, 235, 0), 8, tipLength=0.3)
    buf = BytesIO()
    Image.fromarray(img).save(buf, format="PNG")
    return buf.getvalue()


def test_spatial_mask_sanity_prevents_full_frame_collapse() -> None:
    """E1 & E5: A globally shifted score map must not emit a 100% full-frame defect mask."""
    rgb = np.full((240, 320, 3), 80, dtype=np.uint8)
    # Simulate global domain shift: baseline=5.0 > threshold=1.8, plus one local peak=15.0
    score_map = np.full((240, 320), 5.0, dtype=np.float32)
    score_map[100:130, 140:170] = 15.0

    sp = generate_spatial_evidence(rgb, score_map, threshold=1.8)
    assert sp.mask_sanity_warning is True
    assert sp.area_reliable is False
    assert sp.segmentation_mode == "adaptive_local_contrast_fallback"
    assert sp.valid_inspection_pixels == 240 * 320
    assert sp.mask_dimensions == (240, 320)
    assert sp.affected_area_pct < 25.0
    assert abs(sp.affected_area_pct - (sp.defective_mask_pixels / sp.valid_inspection_pixels) * 100.0) < 1e-3
    assert len(sp.regions) >= 1


def test_markup_contamination_detector_flags_synthetic_arrow() -> None:
    """E4: Hand-drawn bright yellow arrow overlay is detected and flagged."""
    clean_bytes = _make_pcb_like_png(10, arrow=False)
    arrow_bytes = _make_pcb_like_png(10, arrow=True)
    clean_rgb = np.array(Image.open(BytesIO(clean_bytes)).convert("RGB"))
    arrow_rgb = np.array(Image.open(BytesIO(arrow_bytes)).convert("RGB"))

    clean_res = detect_markup_contamination(clean_rgb)
    arrow_res = detect_markup_contamination(arrow_rgb)
    assert clean_res.markup_detected is False
    assert arrow_res.markup_detected is True
    assert arrow_res.markup_region_count >= 1


def test_end_to_end_ood_and_semantic_honesty_gates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E2, E3, E6: OOD input returns REVIEW_REQUIRED and never fabricates a defect class."""
    monkeypatch.setenv("AEGIS_ROOT", str(tmp_path))
    config_mod._settings = None
    session_mod.reset_db_state()
    init_db()
    settings = get_settings()
    db = get_session_factory()()
    try:
        refs = [(f"ref_{i}.png", _make_pcb_like_png(100 + i)) for i in range(4)]
        m = train_reference_model(
            db,
            settings,
            name="test_reliability_pcb_ref",
            description="Reliability test model",
            algorithm="patchcore_lite",
            feature_extractor_name="multiscale_texture_v1",
            image_size=256,
            grid_size=16,
            files=refs,
        )
        activate_model(db, m.id)

        # Completely out-of-domain bright blue/red checkerboard
        ood_img = np.zeros((240, 320, 3), dtype=np.uint8)
        ood_img[::2, ::2] = (240, 30, 30)
        ood_img[1::2, 1::2] = (20, 40, 240)
        buf = BytesIO()
        Image.fromarray(ood_img).save(buf, format="PNG")

        rec = run_inspection(db, settings, buf.getvalue(), "ood_test.png", model_id=m.id)
        prov = json.loads(rec.provenance_json)
        just = prov["justification"]

        assert prov["verdict"] == "REVIEW_REQUIRED"
        assert rec.reliability_state == "uncertain"
        assert rec.review_required is True
        assert just["domain_shift"]["ood_detected"] is True
        assert just["score_calibration_status"] == "uncalibrated_distance"
        assert "UNCONFIRMED" in just["overall_defect_category"] or "REVIEW" in just["overall_defect_category"] or "UNCLASSIFIED" in just["overall_defect_category"]
        assert rec.anomalous_area_ratio < 0.50

        # Also verify marked artifact was generated on disk
        marked_rel = prov.get("marked_rel_path")
        assert marked_rel
        assert (settings.data_dir / marked_rel).exists()
    finally:
        db.close()
        session_mod.reset_db_state()
        config_mod._settings = None


def test_markup_exclusion_preserves_physical_defect_and_excludes_arrow() -> None:
    """Failure A: Yellow arrow pixels are excluded from defect mask while real defect remains."""
    from aegis.engines.reliability import build_markup_exclusion_mask

    img_bytes = _make_pcb_like_png(77, defect=True, arrow=True)
    rgb = np.array(Image.open(BytesIO(img_bytes)).convert("RGB"))
    mk = detect_markup_contamination(rgb)
    assert mk.markup_detected is True
    excl = build_markup_exclusion_mask(rgb, mk)
    assert excl is not None

    # Score map high at both arrow and center defect
    h, w = rgb.shape[:2]
    smap = np.zeros((h, w), dtype=np.float32)
    smap[h // 2 - 12 : h // 2 + 12, w // 2 - 12 : w // 2 + 12] = 5.0
    for r in mk.markup_regions:
        smap[r["y"] : r["y"] + r["height"], r["x"] : r["x"] + r["width"]] = 8.0

    sp = generate_spatial_evidence(rgb, smap, threshold=1.5, exclude_mask=excl)
    assert np.all(sp.mask_gray[excl > 0] == 0)
    assert sp.defective_mask_pixels > 0


def test_defect_taxonomy_and_v2_detector_regression() -> None:
    """Verify full industrial defect taxonomy and v2 FPN/ROI regression gates."""
    from aegis.engines.defect_classifier import DEFECT_TAXONOMY, SupervisedPCBDefectDetectorV2

    assert len(DEFECT_TAXONOMY) >= 18
    assert "burn" in DEFECT_TAXONOMY
    assert "solder_bridge" in DEFECT_TAXONOMY
    assert "oxidation" in DEFECT_TAXONOMY
    assert "unclassified" in DEFECT_TAXONOMY

    root = Path(__file__).resolve().parents[2]
    ckpt = root / "data" / "models" / "pcb_defect_detector_v2.pt"
    if ckpt.is_file():
        det = SupervisedPCBDefectDetectorV2(ckpt)
        # Verify HIST-02 yellow-arrow exclusion & HIST-03 burn detection
        img3 = root / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img3_media_1798424809727_9e16871f.jpg"
        if img3.is_file():
            rgb3 = np.array(Image.open(img3).convert("RGB"), dtype=np.uint8)
            out3 = det.predict(rgb3)
            assert out3.anomaly_detected is True
            assert out3.affected_area_pct < 25.0
            assert len(out3.regions) >= 1

        img2 = root / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img2_media_1798424805120_2983f1c2.jpg"
        if img2.is_file():
            from aegis.engines.reliability import build_markup_exclusion_mask

            rgb2 = np.array(Image.open(img2).convert("RGB"), dtype=np.uint8)
            mk2 = detect_markup_contamination(rgb2)
            excl2 = build_markup_exclusion_mask(rgb2, mk2)
            assert mk2.markup_detected is True
            assert excl2 is not None
            out2 = det.predict(rgb2, exclude_mask=excl2)
            assert np.all(out2.binary_mask_full[excl2 > 0] == 0)
            assert out2.affected_area_pct < 15.0


def test_history_register_api_and_leakage_invariant() -> None:
    """Verify history register endpoints and zero cross-split board leakage."""
    from fastapi.testclient import TestClient

    from aegis.main import create_app

    root = Path(__file__).resolve().parents[2]
    manifest_p = root / "data" / "datasets" / "pcb_unified_manifest_v2.json"
    if manifest_p.is_file():
        m = json.loads(manifest_p.read_text(encoding="utf-8"))
        assert m["split_counts"]["train"] > 0
        assert m["split_counts"]["val"] > 0
        assert m["split_counts"]["test"] > 0

    reg_p = root / "docs" / "validation" / "complete_history" / "image_history_register.json"
    if reg_p.is_file():
        client = TestClient(create_app())
        r = client.get("/api/v1/history/register")
        assert r.status_code == 200
        data = r.json()
        assert len(data["records"]) >= 7
        exp = client.get("/api/v1/history/export?image_id=HIST-01")
        assert exp.status_code == 200
        asset = client.get("/api/v1/history/assets/HIST-01/v2_marked")
        asset_path = root / "docs/validation/complete_history/assets/HIST-01_v2_marked.png"
        assert asset.status_code == (200 if asset_path.is_file() else 404)
        bad = client.get("/api/v1/history/assets/HIST-01/nonexistent_asset")
        assert bad.status_code == 404


def test_composite_collage_gate_and_pin_inspector_regressions() -> None:
    """Priorities 1 & 3: Reject HIST-07 collage cleanly and localize HIST-05 bent pin."""
    from aegis.engines.pin_inspector import inspect_header_pins
    from aegis.engines.reliability import detect_composite_collage

    root = Path(__file__).resolve().parents[2]

    # Single-board HIST-01..05 must NOT be rejected as collages
    for fname in (
        "img1_media_1798424788818_e1e5d3c0.jpg",
        "img2_media_1798424805120_2983f1c2.jpg",
        "img3_media_1798424809727_9e16871f.jpg",
        "img4_media_1798424813070_42d66088.jpg",
        "img5_media_1798424817008_30d56e03.jpg",
    ):
        p = root / "docs" / "validation" / "five_image_independent_validation" / "originals" / fname
        if p.is_file():
            rgb = np.array(Image.open(p).convert("RGB"), dtype=np.uint8)
            assert detect_composite_collage(rgb).is_composite is False, fname

    # Composite side-by-side collage HIST-07 MUST be flagged UNSUPPORTED COMPOSITE IMAGE
    h7 = root / "data" / "uploads" / "b8f556d6929d47259e5b039fa0aab9cd.jpg"
    if h7.is_file():
        rgb7 = np.array(Image.open(h7).convert("RGB"), dtype=np.uint8)
        cc = detect_composite_collage(rgb7)
        assert cc.is_composite is True
        assert "UNSUPPORTED COMPOSITE IMAGE" in cc.status_label

    # Native-resolution pin inspector MUST detect bent Vcc pin on HIST-05 near GT (538, 232)
    h5 = root / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img5_media_1798424817008_30d56e03.jpg"
    if h5.is_file():
        rgb5 = np.array(Image.open(h5).convert("RGB"), dtype=np.uint8)
        pr = inspect_header_pins(rgb5)
        assert pr.experimental is True
        assert pr.defects_found >= 1
        assert pr.findings[0].defect_type == "bent_connector_pin"
        assert abs(pr.findings[0].x - 538) <= 30
        assert abs(pr.findings[0].y - 232) <= 30


def test_chal21_grid_collage_rejected_with_zero_single_board_fps() -> None:
    """V5 regression: Reject CHAL-21 3x2/grid solder collage while keeping 0/32 single-board FPs."""
    import json

    from aegis.engines.reliability import detect_composite_collage

    root = Path(__file__).resolve().parents[2]
    mf_p = root / "data" / "datasets" / "external_challenge_v4" / "locked_challenge_manifest.json"
    if not mf_p.is_file():
        return
    mf = json.loads(mf_p.read_text(encoding="utf-8"))
    for rec in mf["records"]:
        img_p = root / rec["local_rel_path"]
        if not img_p.is_file():
            continue
        rgb = np.array(Image.open(img_p).convert("RGB"), dtype=np.uint8)
        cc = detect_composite_collage(rgb)
        if rec["is_composite_challenge"]:
            assert cc.is_composite is True, f"Missed collage {rec['challenge_id']}"
        else:
            assert cc.is_composite is False, f"False positive collage on {rec['challenge_id']}: {cc.reason}"
