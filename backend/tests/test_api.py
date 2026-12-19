"""Integration tests for AEGIS FastAPI REST API."""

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


def _make_png_bytes(seed: int, defect: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.full((256, 256, 3), 130, dtype=np.float32)
    img += rng.normal(0, 8, (256, 1, 1))
    img += rng.normal(0, 5, (256, 256, 1))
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
    app = create_app()
    with TestClient(app) as c:
        yield c
    session_mod.reset_db_state()
    config_mod._settings = None


def test_full_api_workflow_train_inspect_artifacts(client: TestClient):
    # Health & hardware
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    hw = client.get("/api/v1/system/hardware")
    assert hw.status_code == 200
    assert "ram_total_gb" in hw.json()

    # Train PaDiM-lite model on 4 normal images
    files = [("files", (f"norm_{i}.png", _make_png_bytes(i), "image/png")) for i in range(4)]
    tr = client.post(
        "/api/v1/models/train",
        data={"name": "Brushed Metal Baseline", "algorithm": "padim_lite", "image_size": "256"},
        files=files,
    )
    assert tr.status_code == 201, tr.text
    model = tr.json()
    assert model["status"] == "ready"
    assert model["reference_count"] == 4
    model_id = model["id"]

    # Inspect defective image
    ins = client.post(
        "/api/v1/inspections",
        data={"model_id": model_id, "overlay_opacity": "0.5"},
        files={"file": ("defect.png", _make_png_bytes(42, defect=True), "image/png")},
    )
    assert ins.status_code == 201, ins.text
    data = ins.json()
    assert data["status"] == "completed"
    assert data["anomaly_detected"] is True
    assert data["region_count"] >= 1
    assert data["score_is_calibrated"] is False

    # Verify visual & JSON artifacts download cleanly
    for kind in ("original", "heatmap", "overlay", "mask", "report"):
        ar = client.get(f"/api/v1/inspections/{data['id']}/artifacts/{kind}")
        assert ar.status_code == 200, f"Missing artifact: {kind}"

    # Verify quality-gate abstention on pure black image
    black_buf = io.BytesIO()
    Image.fromarray(np.zeros((256, 256, 3), dtype=np.uint8)).save(black_buf, format="PNG")
    abs_res = client.post(
        "/api/v1/inspections",
        data={"model_id": model_id},
        files={"file": ("dark.png", black_buf.getvalue(), "image/png")},
    )
    assert abs_res.status_code == 201
    assert abs_res.json()["status"] == "abstained"
    assert abs_res.json()["abstained"] is True
    assert abs_res.json()["review_required"] is True

    # Invalid file rejected with 400
    bad = client.post(
        "/api/v1/inspections",
        files={"file": ("bad.png", b"not-an-image", "image/png")},
    )
    assert bad.status_code == 400
