"""Tests for pixel evaluation metrics, tiling reconstruction, model verify, and evidence exports."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from aegis.core import config as config_mod
from aegis.db import session as session_mod
from aegis.engines.evaluation import evaluate_pixel_metrics, threshold_sweep
from aegis.engines.preprocessing import stitch_tile_scores, tile_image
from aegis.main import create_app
from aegis.services.models import model_cache


def _make_png(seed: int, defect: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.full((256, 256, 3), 130, dtype=np.float32)
    img += rng.normal(0, 14, (256, 1, 1))
    img += rng.normal(0, 6, (256, 256, 1))
    arr = np.clip(img, 0, 255).astype(np.uint8)
    if defect:
        cv2.rectangle(arr, (130, 120), (190, 180), (20, 20, 20), -1)
        cv2.line(arr, (120, 150), (205, 150), (250, 30, 30), 3)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AEGIS_ROOT", str(tmp_path))
    config_mod._settings = None
    session_mod.reset_db_state()
    model_cache.invalidate()
    app = create_app()
    with TestClient(app) as c:
        yield c
    model_cache.invalidate()
    session_mod.reset_db_state()
    config_mod._settings = None


def test_pixel_metrics_and_threshold_sweep():
    gt = np.zeros((32, 32), dtype=np.uint8)
    gt[10:20, 10:20] = 1
    score = np.full((32, 32), 0.1, dtype=np.float32)
    score[10:20, 10:20] = 2.0

    m = evaluate_pixel_metrics(gt, score, threshold=1.0)
    assert m.pixel_auroc == 1.0
    assert m.iou == 1.0
    assert m.dice == 1.0
    assert m.precision == 1.0
    assert m.recall == 1.0

    # Single-class mask returns pixel_auroc=None rather than crashing
    empty_gt = np.zeros((16, 16), dtype=np.uint8)
    m_empty = evaluate_pixel_metrics(empty_gt, np.zeros((16, 16), dtype=np.float32), threshold=0.5)
    assert m_empty.pixel_auroc is None

    sweep = threshold_sweep([0, 0, 0, 1, 1, 1], [0.1, 0.2, 0.3, 1.2, 1.5, 1.8], steps=5)
    assert len(sweep) >= 2
    assert all("f1" in row and "threshold" in row for row in sweep)


def test_tiling_and_overlap_stitch_non_square():
    rgb = np.zeros((300, 420, 3), dtype=np.uint8)
    tiles, specs = tile_image(rgb, tile_size=128, overlap=0.25)
    assert len(tiles) == len(specs)
    assert len(tiles) >= 9
    assert all(t.shape == (128, 128, 3) for t in tiles)

    # Constant tile scores reconstruct accurately across every pixel
    const_scores = [np.full((16, 16), 3.5, dtype=np.float32) for _ in specs]
    stitched = stitch_tile_scores(const_scores, specs, orig_height=300, orig_width=420)
    assert stitched.shape == (300, 420)
    assert np.allclose(stitched, 3.5, atol=1e-3)

    # Small non-square image smaller than tile_size covers 100% of pixels cleanly
    small = np.zeros((80, 96, 3), dtype=np.uint8)
    s_tiles, s_specs = tile_image(small, tile_size=256, overlap=0.25)
    assert len(s_tiles) >= 1
    assert all(sp.width == 80 and sp.height == 80 for sp in s_specs)

    # Empty anomaly maps reconstruct to exact zeros at original (80, 96) shape
    zero_maps = [np.zeros((16, 16), dtype=np.float32) for _ in s_specs]
    zeros = stitch_tile_scores(zero_maps, s_specs, 80, 96)
    assert zeros.shape == (80, 96)
    assert float(np.max(zeros)) == 0.0


def test_model_verify_and_inspection_exports(client: TestClient, tmp_path: Path):
    refs = [("files", (f"r{i}.png", _make_png(i), "image/png")) for i in range(3)]
    tr = client.post(
        "/api/v1/models/train",
        data={"name": "Export Model", "algorithm": "padim_lite"},
        files=refs,
    )
    assert tr.status_code == 201
    mid = tr.json()["id"]

    # Integrity verify endpoint passes cleanly
    v_ok = client.get(f"/api/v1/models/{mid}/verify")
    assert v_ok.status_code == 200
    assert v_ok.json()["integrity_ok"] is True

    # Run inspection & verify CSV + ZIP bundle exports
    ins = client.post(
        "/api/v1/inspections",
        data={"model_id": mid},
        files={"file": ("defect.png", _make_png(77, defect=True), "image/png")},
    )
    assert ins.status_code == 201
    iid = ins.json()["id"]

    csv_res = client.get(f"/api/v1/inspections/{iid}/export/csv")
    assert csv_res.status_code == 200
    assert "region_id" in csv_res.text

    zip_res = client.get(f"/api/v1/inspections/{iid}/export/bundle")
    assert zip_res.status_code == 200
    assert zip_res.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zip_res.content), "r") as zf:
        names = set(zf.namelist())
        assert "report.json" in names
        assert "regions.csv" in names
        assert "original.png" in names
        assert "overlay.png" in names
        assert "heatmap.png" in names
        assert "mask.png" in names

    # Tamper artifact -> verify endpoint detects mismatch without crashing
    (tmp_path / "data" / "models" / f"{mid}.pkl").write_bytes(b"tampered")
    v_bad = client.get(f"/api/v1/models/{mid}/verify")
    assert v_bad.status_code == 200
    assert v_bad.json()["integrity_ok"] is False
    assert "mismatch" in v_bad.json()["reason"].lower()


def test_benchmark_cli_with_pixel_masks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import sys

    monkeypatch.setenv("AEGIS_ROOT", str(tmp_path))
    config_mod._settings = None
    scripts_dir = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts_dir))
    import run_benchmark as rb

    ds = tmp_path / "data" / "datasets" / "mini_cli"
    for split, sub, seed, defect in [
        ("train", "normal", 1, False),
        ("train", "normal", 2, False),
        ("val", "normal", 3, False),
        ("val", "anomaly", 4, True),
        ("test", "normal", 5, False),
        ("test", "anomaly", 6, True),
    ]:
        p = ds / split / sub
        p.mkdir(parents=True, exist_ok=True)
        (p / f"{split}_{sub}_{seed}.png").write_bytes(_make_png(seed, defect=defect))
        if defect:
            gt_dir = ds / "ground_truth" / split
            gt_dir.mkdir(parents=True, exist_ok=True)
            mask = np.zeros((256, 256), dtype=np.uint8)
            cv2.rectangle(mask, (130, 120), (190, 180), 255, -1)
            cv2.imwrite(str(gt_dir / f"{split}_{sub}_{seed}.png"), mask)

    out_json = tmp_path / "data" / "reports" / "cli_bench.json"
    report = rb.run_benchmark(
        dataset_dir=ds,
        algorithm="patchcore_lite",
        feature_extractor="multiscale_texture_v1",
        output_path=out_json,
    )
    assert out_json.exists()
    assert report["val"]["auroc"] == 1.0
    assert report["test"]["auroc"] == 1.0
    assert report["test"]["pixel_mask_count"] == 1
    assert report["test"]["mean_pixel_auroc"] is not None
    assert report["score_is_calibrated"] is False
    assert "run_benchmark" in sys.modules
    config_mod._settings = None
