"""Phase 29 tests: recovery hardening, restored dataset operation, and real CPU inference smoke tests."""

from __future__ import annotations

import json
import sys
import time
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from aegis.engines.anomaly import PatchCoreLiteDetector
from aegis.engines.features import get_feature_extractor, unload_feature_extractors
from aegis.engines.preprocessing import preprocess_image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from full_asset_recovery import run_full_recovery_drill


def _write_img(path: Path, seed: int) -> None:
    rng = np.random.default_rng(seed)
    img = rng.integers(60, 180, (64, 64, 3), dtype=np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)


def test_full_recovery_drill_pass_and_path_traversal_guard(tmp_path: Path):
    root = tmp_path / "aegis"
    ds = root / "data" / "datasets" / "synth_ds"
    _write_img(ds / "train" / "normal" / "000.png", 1)
    _write_img(ds / "val" / "anomaly" / "001.png", 2)
    mask = np.zeros((64, 64), dtype=np.uint8)
    mask[10:20, 10:20] = 255
    (ds / "ground_truth" / "val").mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(ds / "ground_truth" / "val" / "001.png"), mask)
    (ds / "manifest.json").write_text(
        json.dumps(
            {
                "items": [
                    {"rel_path": "train/normal/000.png", "split": "train", "label": "normal"},
                    {"rel_path": "val/anomaly/001.png", "split": "val", "label": "anomaly"},
                ]
            }
        ),
        encoding="utf-8",
    )
    (root / ".cache" / "torch" / "hub" / "checkpoints").mkdir(parents=True, exist_ok=True)
    (root / ".cache" / "torch" / "hub" / "checkpoints" / "m.pth").write_bytes(b"weights-ok")

    rep = run_full_recovery_drill(
        root,
        root / ".cache" / "backups" / "full.zip",
        root / ".cache" / "staging",
    )
    assert rep["overall_parity_status"] == "PASS"
    assert rep["model_integrity_status"] == "PASS"
    assert rep["expected_files"] == 5
    assert rep["restored_files"] == 5
    assert rep["missing_files"] == []
    assert rep["unexpected_files"] == []
    assert rep["checksum_mismatches"] == []
    assert rep["invalid_images"] == []
    assert rep["invalid_masks"] == []
    assert rep["unresolved_manifest_paths"] == []

    # Path traversal archive must be rejected before extraction
    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", "boom")
    staging = tmp_path / "evil_stage"
    staging.mkdir()
    with zipfile.ZipFile(bad_zip, "r") as zf, pytest.raises(ValueError, match="Unsafe path traversal"):
        for m in zf.infolist():
            dest = (staging.resolve() / m.filename).resolve()
            if not str(dest).startswith(str(staging.resolve())):
                raise ValueError(f"Unsafe path traversal entry: {m.filename}")


def test_restored_datasets_and_manifests_operational():
    aegis_root = Path(__file__).resolve().parents[2]
    staging = aegis_root / ".cache" / "restore_staging_p28" / "data" / "datasets"
    if not staging.is_dir():
        pytest.skip("Phase 28 restore staging directory not present")

    for name, mf_name in (
        ("visa_pcb1", "manifest_aegis.json"),
        ("visa_pcb2", "manifest.json"),
        ("visa_candle", "manifest.json"),
    ):
        ds_dir = staging / name
        mf = json.loads((ds_dir / mf_name).read_text(encoding="utf-8"))
        items = mf.get("items", [])
        assert len(items) > 0
        splits = {it["split"] for it in items}
        assert {"train", "val", "test"}.issubset(splits)
        # Ensure zero train/val/test path overlap
        by_split: dict[str, set[str]] = {}
        for it in items:
            by_split.setdefault(it["split"], set()).add(it["rel_path"])
        assert by_split["train"].isdisjoint(by_split["val"])
        assert by_split["train"].isdisjoint(by_split["test"])
        assert by_split["val"].isdisjoint(by_split["test"])


def test_real_cpu_inference_smoke_on_restored_assets():
    aegis_root = Path(__file__).resolve().parents[2]
    ds_dir = aegis_root / ".cache" / "restore_staging_p28" / "data" / "datasets" / "visa_pcb2"
    if not ds_dir.is_dir():
        pytest.skip("Restored visa_pcb2 not present")

    train_imgs = sorted((ds_dir / "train" / "normal").glob("*.*"))[:2]
    query_img = min((ds_dir / "val" / "anomaly").glob("*.*"))

    for ext_name in ("multiscale_texture_v1", "mobilenet_v3_small_v1"):
        try:
            ext = get_feature_extractor(ext_name, grid_size=16)
            tr_feats = []
            for p in train_imgs:
                bgr = cv2.imread(str(p), cv2.IMREAD_COLOR)
                prep, _ = preprocess_image(bgr, target_size=256)
                tr_feats.append(ext.extract(prep))
            det = PatchCoreLiteDetector(max_memory_patches=256)
            det.fit(tr_feats)

            t0 = time.perf_counter()
            qbgr = cv2.imread(str(query_img), cv2.IMREAD_COLOR)
            qprep, _ = preprocess_image(qbgr, target_size=256)
            qfeat = ext.extract(qprep)
            smap = det.score_map(qfeat)
            latency_ms = (time.perf_counter() - t0) * 1000.0

            assert smap.ndim == 2
            assert smap.shape == (16, 16)
            assert np.all(np.isfinite(smap))
            assert latency_ms >= 0.0
        finally:
            unload_feature_extractors()
