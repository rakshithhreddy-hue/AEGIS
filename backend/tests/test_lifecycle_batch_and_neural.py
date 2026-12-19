"""Integration tests for model lifecycle, integrity, reliability, batches, and benchmarks."""

from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from aegis.core import config as config_mod
from aegis.db import session as session_mod
from aegis.main import create_app
from aegis.services.batch import recover_interrupted_batches
from aegis.services.models import model_cache


def _make_png(seed: int, defect: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.full((256, 256, 3), 130, dtype=np.float32)
    img += rng.normal(0, 14, (256, 1, 1))
    img += rng.normal(0, 6, (256, 256, 1))
    arr = np.clip(img, 0, 255).astype(np.uint8)
    if defect:
        cv2.rectangle(arr, (140, 140), (190, 190), (20, 20, 20), -1)
        cv2.line(arr, (130, 165), (205, 165), (250, 30, 30), 3)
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


def test_model_lifecycle_integrity_and_review(client: TestClient, tmp_path: Path):
    ext = client.get("/api/v1/models/extractors")
    assert ext.status_code == 200
    names = {e["name"] for e in ext.json()}
    assert {"multiscale_texture_v1", "resnet18_v1", "mobilenet_v3_small_v1"}.issubset(names)

    # Register untrained draft model
    draft = client.post(
        "/api/v1/models",
        json={
            "name": "Draft Metal",
            "algorithm": "padim_lite",
            "feature_extractor": "multiscale_texture_v1",
            "image_size": 256,
            "grid_size": 16,
        },
    )
    assert draft.status_code == 201
    mid = draft.json()["id"]
    assert draft.json()["status"] == "untrained"

    # Cannot activate or inspect with untrained model
    assert client.post(f"/api/v1/models/{mid}/activate").status_code == 409
    bad_ins = client.post(
        "/api/v1/inspections",
        data={"model_id": mid},
        files={"file": ("t.png", _make_png(1), "image/png")},
    )
    assert bad_ins.status_code == 409

    # Fit existing draft
    refs = [("files", (f"r{i}.png", _make_png(i), "image/png")) for i in range(4)]
    fitted = client.post(f"/api/v1/models/{mid}/fit", files=refs)
    assert fitted.status_code == 200, fitted.text
    assert fitted.json()["status"] == "ready"
    assert len(fitted.json()["artifact_sha256"]) == 64

    # Activate model
    act = client.post(f"/api/v1/models/{mid}/activate")
    assert act.status_code == 200
    assert act.json()["is_active"] is True

    # Deactivate model
    deact = client.post(f"/api/v1/models/{mid}/deactivate")
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Re-activate for inspection check
    act2 = client.post(f"/api/v1/models/{mid}/activate")
    assert act2.status_code == 200
    assert act2.json()["is_active"] is True

    # Run inspection & save human review decision
    ins = client.post(
        "/api/v1/inspections",
        data={"model_id": mid},
        files={"file": ("defect.png", _make_png(99, defect=True), "image/png")},
    )
    assert ins.status_code == 201
    ins_data = ins.json()
    assert ins_data["reliability_state"] in ("anomalous", "uncertain")
    assert ins_data["review_required"] is True

    rev = client.patch(
        f"/api/v1/inspections/{ins_data['id']}/review",
        json={"human_decision": "confirmed_anomaly", "review_notes": "Verified dark scratch"},
    )
    assert rev.status_code == 200
    assert rev.json()["human_decision"] == "confirmed_anomaly"
    assert rev.json()["review_required"] is False

    # Filter history by reliability state
    hist = client.get(
        f"/api/v1/inspections?reliability_state={ins_data['reliability_state']}"
    )
    assert hist.status_code == 200
    assert len(hist.json()) == 1

    # Tamper artifact on disk -> SHA-256 integrity guard must block load
    model_cache.invalidate()
    artifact_file = tmp_path / "data" / "models" / f"{mid}.pkl"
    artifact_file.write_bytes(b"corrupted-tampered-bytes")
    tampered = client.post(
        "/api/v1/inspections",
        data={"model_id": mid},
        files={"file": ("t2.png", _make_png(2), "image/png")},
    )
    assert tampered.status_code == 409
    assert "integrity" in tampered.json()["detail"].lower()


def test_batch_partial_failure_export_and_recovery(client: TestClient):
    refs = [("files", (f"r{i}.png", _make_png(10 + i), "image/png")) for i in range(3)]
    m = client.post(
        "/api/v1/models/train",
        data={"name": "Batch Model", "algorithm": "padim_lite"},
        files=refs,
    )
    assert m.status_code == 201
    mid = m.json()["id"]

    # 2 valid + 1 invalid corrupted file -> completed_with_errors
    files = [
        ("files", ("ok.png", _make_png(20), "image/png")),
        ("files", ("corrupt.png", b"not-an-image", "image/png")),
        ("files", ("defect.png", _make_png(20, defect=True), "image/png")),
    ]
    res = client.post(
        "/api/v1/batches",
        data={"name": "Mixed Batch", "model_id": mid, "run_sync": "true"},
        files=files,
    )
    assert res.status_code == 201, res.text
    job = res.json()
    assert job["status"] == "completed_with_errors"
    assert job["total_items"] == 3
    assert job["succeeded_items"] == 2
    assert job["failed_items"] == 1
    assert job["anomaly_count"] >= 1

    # Exports
    ej = client.get(f"/api/v1/batches/{job['id']}/export/json")
    assert ej.status_code == 200
    assert job["id"] in ej.text

    ec = client.get(f"/api/v1/batches/{job['id']}/export/csv")
    assert ec.status_code == 200
    assert "corrupt.png" in ec.text

    # Test startup recovery marks stranded jobs interrupted
    db = session_mod.get_session_factory()()
    try:
        from aegis.db.models import BatchJobRecord

        stranded = BatchJobRecord(name="Stranded", status="running", total_items=1)
        db.add(stranded)
        db.commit()
        count = recover_interrupted_batches(db)
        assert count == 1
        db.refresh(stranded)
        assert stranded.status == "interrupted"
    finally:
        db.close()


def test_real_dataset_benchmark_and_manifest(client: TestClient, tmp_path: Path):
    # Train a ready model
    refs = [("files", (f"r{i}.png", _make_png(30 + i), "image/png")) for i in range(4)]
    m = client.post(
        "/api/v1/models/train",
        data={"name": "Bench Model", "algorithm": "padim_lite"},
        files=refs,
    )
    assert m.status_code == 201
    mid = m.json()["id"]

    # Create dataset with val and test splits
    ds_dir = tmp_path / "data" / "datasets" / "metal_bench"
    for split in ("val", "test"):
        (ds_dir / split / "normal").mkdir(parents=True)
        (ds_dir / split / "anomaly").mkdir(parents=True)
        (ds_dir / split / "normal" / f"{split}_n.png").write_bytes(_make_png(50))
        (ds_dir / split / "anomaly" / f"{split}_a.png").write_bytes(_make_png(50, defect=True))

    reg = client.post(
        "/api/v1/datasets/register",
        json={"name": "metal_bench", "version": "1.0", "license_name": "synthetic", "rel_path": "metal_bench"},
    )
    assert reg.status_code == 201
    ds_id = reg.json()["id"]

    man = client.get(f"/api/v1/datasets/{ds_id}/manifest")
    assert man.status_code == 200
    assert man.json()["total_items"] == 4

    # Tuning on held-out 'test' split must be rejected
    bad_bm = client.post(
        "/api/v1/benchmarks/run-dataset",
        json={
            "name": "Leak Attempt",
            "model_id": mid,
            "dataset_id": ds_id,
            "split": "test",
            "calibration_method": "youden",
        },
    )
    assert bad_bm.status_code == 400

    # Valid run on 'val' with Youden threshold selection
    val_bm = client.post(
        "/api/v1/benchmarks/run-dataset",
        json={
            "name": "Val Benchmark",
            "model_id": mid,
            "dataset_id": ds_id,
            "split": "val",
            "calibration_method": "youden",
        },
    )
    assert val_bm.status_code == 201, val_bm.text
    assert val_bm.json()["auroc"] == 1.0
    assert val_bm.json()["mean_latency_ms"] is not None

    # Valid held-out 'test' run using model threshold
    test_bm = client.post(
        "/api/v1/benchmarks/run-dataset",
        json={"name": "Test Benchmark", "model_id": mid, "dataset_id": ds_id, "split": "test"},
    )
    assert test_bm.status_code == 201, test_bm.text
    assert test_bm.json()["auroc"] == 1.0

    # Promoting a threshold from 'test' split must be rejected
    bad_promo = client.post(f"/api/v1/benchmarks/{test_bm.json()['id']}/apply-threshold")
    assert bad_promo.status_code == 400

    # Promoting a threshold from 'val' split succeeds and preserves uncalibrated flag
    good_promo = client.post(f"/api/v1/benchmarks/{val_bm.json()['id']}/apply-threshold")
    assert good_promo.status_code == 200, good_promo.text
    assert good_promo.json()["threshold"] == pytest.approx(val_bm.json()["threshold_used"], rel=1e-3)
    assert good_promo.json()["score_is_calibrated"] is False


def test_clean_corrupt_image_error_message(client: TestClient):
    res = client.post(
        "/api/v1/inspections",
        files={"file": ("bad.png", b"definitely-not-an-image", "image/png")},
    )
    assert res.status_code == 400
    detail = res.json()["detail"]
    assert "BytesIO" not in detail
    assert "unrecognized" in detail.lower()


def test_youden_threshold_precision_no_rounding_drop():
    from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold

    labels = [0, 0, 1, 1]
    scores = [17.123456, 18.234567, 143.59996, 144.234567]
    cal = select_validation_threshold(labels, scores, method="youden")
    ev = evaluate_predictions(labels, scores, threshold=cal["threshold"])
    assert ev.auroc == 1.0
    assert ev.recall == 1.0
    assert ev.f1 == 1.0
    assert ev.fnr == 0.0
