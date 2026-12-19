"""Unit tests for AEGIS core path confinement and AI/CV engines."""

from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from aegis.core.config import Settings
from aegis.core.paths import ensure_within_root, sanitize_filename
from aegis.engines.anomaly import AnomalyModelError, PaDiMLiteDetector, PatchCoreLiteDetector
from aegis.engines.features import MultiScaleTextureExtractor
from aegis.engines.ingestion import IngestionError, decode_and_validate_image
from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image
from aegis.engines.quality import assess_image_quality
from aegis.engines.spatial import generate_spatial_evidence


def _make_surface_image(
    width: int = 256,
    height: int = 256,
    seed: int = 0,
    with_defect: bool = False,
) -> np.ndarray:
    """Create a realistic synthetic brushed-metal industrial texture image."""
    rng = np.random.default_rng(seed)
    base = np.full((height, width, 3), 135, dtype=np.float32)
    # Horizontal brushed-metal streaks + fine grain
    streaks = rng.normal(0, 10, (height, 1, 1)).astype(np.float32)
    grain = rng.normal(0, 6, (height, width, 1)).astype(np.float32)
    img = np.clip(base + streaks + grain, 0, 255).astype(np.uint8)
    if with_defect:
        # High-contrast dark crack/scratch region in lower-right quadrant
        cv2.rectangle(img, (165, 160), (205, 200), (25, 20, 20), -1)
        cv2.line(img, (150, 175), (215, 185), (245, 40, 40), 3)
    return img


def _encode_png(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def test_path_confinement_blocks_traversal(tmp_path: Path):
    root = tmp_path / "aegis"
    root.mkdir()
    safe = ensure_within_root(root / "data" / "file.png", root=root)
    assert safe.is_relative_to(root.resolve())

    with pytest.raises(ValueError):
        ensure_within_root(root / ".." / "escape.png", root=root)


def test_sanitize_filename():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("bad name@#.png") == "bad_name.png"


def test_ingestion_valid_and_invalid(tmp_path: Path):
    settings = Settings(root=tmp_path)
    arr = _make_surface_image(128, 96, seed=1)
    meta, decoded = decode_and_validate_image(_encode_png(arr), "sample.png", settings)
    assert meta["image_format"] == "PNG"
    assert meta["width"] == 128 and meta["height"] == 96
    assert decoded.shape == (96, 128, 3)

    # Spoofed extension with garbage payload must fail
    with pytest.raises(IngestionError):
        decode_and_validate_image(b"not an image", "fake.png", settings)

    # Empty file must fail
    with pytest.raises(IngestionError):
        decode_and_validate_image(b"", "empty.png", settings)

    # Too-small image must fail
    tiny = np.zeros((16, 16, 3), dtype=np.uint8)
    with pytest.raises(IngestionError):
        decode_and_validate_image(_encode_png(tiny), "tiny.png", settings)


def test_quality_gate_detects_bad_images():
    good = _make_surface_image(256, 256, seed=2)
    q_good = assess_image_quality(good)
    assert q_good.passed is True

    dark = np.full((256, 256, 3), 5, dtype=np.uint8)
    q_dark = assess_image_quality(dark)
    assert q_dark.passed is False
    assert any("underexposure" in r.lower() for r in q_dark.rejection_reasons)

    flat = np.full((256, 256, 3), 128, dtype=np.uint8)
    q_flat = assess_image_quality(flat)
    assert q_flat.passed is False
    assert any("blur" in r.lower() or "contrast" in r.lower() for r in q_flat.rejection_reasons)


def test_preprocessing_inverse_coordinate_mapping():
    non_square = _make_surface_image(320, 180, seed=3)
    letterboxed, meta = preprocess_image(non_square, target_size=256)
    assert letterboxed.shape == (256, 256, 3)
    smap = np.random.default_rng(0).uniform(0, 1, (16, 16)).astype(np.float32)
    restored = inverse_map_score_map(smap, meta)
    assert restored.shape == (180, 320)
    assert np.all(np.isfinite(restored))


def test_padim_and_patchcore_detect_synthetic_defect():
    extractor = MultiScaleTextureExtractor(grid_size=16)
    normal_feats = []
    for s in range(6):
        img = _make_surface_image(256, 256, seed=10 + s, with_defect=False)
        lb, _ = preprocess_image(img, 256)
        normal_feats.append(extractor.extract(lb))

    normal_test_img = _make_surface_image(256, 256, seed=99, with_defect=False)
    defect_test_img = _make_surface_image(256, 256, seed=99, with_defect=True)
    lb_n, _ = preprocess_image(normal_test_img, 256)
    lb_d, meta_d = preprocess_image(defect_test_img, 256)
    feat_n = extractor.extract(lb_n)
    feat_d = extractor.extract(lb_d)

    # PaDiM-lite
    padim = PaDiMLiteDetector()
    with pytest.raises(AnomalyModelError):
        padim.predict(feat_n)  # untrained must raise
    padim.fit(normal_feats)
    pred_n = padim.predict(feat_n)
    pred_d = padim.predict(feat_d)
    assert pred_d.image_score > pred_n.image_score
    assert pred_d.anomaly_detected is True

    # Spatial localisation should detect a region overlapping the defect area
    full_map = inverse_map_score_map(pred_d.patch_score_map, meta_d)
    spatial = generate_spatial_evidence(defect_test_img, full_map, threshold=pred_d.threshold)
    assert len(spatial.regions) >= 1
    assert spatial.heatmap_rgb.shape == defect_test_img.shape
    assert spatial.overlay_rgb.shape == defect_test_img.shape
    assert spatial.mask_gray.shape == defect_test_img.shape[:2]

    # PatchCore-lite
    pcore = PatchCoreLiteDetector(max_memory_patches=512, n_neighbors=3)
    pcore.fit(normal_feats)
    pc_n = pcore.predict(feat_n)
    pc_d = pcore.predict(feat_d)
    assert pc_d.image_score > pc_n.image_score
    assert pc_d.anomaly_detected is True
