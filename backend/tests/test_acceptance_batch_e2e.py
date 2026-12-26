"""End-to-end acceptance test: 5-item mixed industrial batch, review, and export (isolated DB)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core import config as config_mod
from aegis.db.models import Base
from aegis.db.session import get_db
from aegis.main import create_app


def _make_png_bytes(seed: int, defect: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    arr = np.clip(rng.normal(128, 20, (96, 96, 3)), 0, 255).astype(np.uint8)
    if defect:
        arr[30:60, 30:60] = (245, 25, 25)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def test_mixed_five_item_batch_acceptance(tmp_path: Path, monkeypatch):
    s = config_mod.Settings(root=tmp_path)
    for d in (
        s.db_dir,
        s.uploads_dir,
        s.derived_dir,
        s.models_dir,
        s.features_dir,
        s.reports_dir,
        s.logs_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    eng = create_engine(f"sqlite:///{s.db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autocommit=False, autoflush=False)

    monkeypatch.setattr("aegis.core.config.get_settings", lambda: s)
    monkeypatch.setattr("aegis.api.routes.get_settings", lambda: s)
    monkeypatch.setattr("aegis.db.session.get_session_factory", lambda: TestSession)
    monkeypatch.setattr("aegis.services.batch.get_session_factory", lambda: TestSession)

    app = create_app()

    def _override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    # 1. Create and train a lightweight multiscale_texture_v1 model on 3 normal references
    ref_files = [
        ("files", (f"ref_{i}.png", _make_png_bytes(10 + i, defect=False), "image/png"))
        for i in range(3)
    ]
    r_train = client.post(
        "/api/v1/models/train",
        data={
            "name": "p52_batch_accept",
            "algorithm": "patchcore_lite",
            "feature_extractor": "multiscale_texture_v1",
            "image_size": "96",
            "grid_size": "8",
            "max_memory_patches": "64",
        },
        files=ref_files,
    )
    assert r_train.status_code == 201, r_train.text
    model_id = r_train.json()["id"]

    # 2. Submit 5-item mixed batch: normal, anomaly, exact duplicate of normal, corrupt, unsupported
    normal_bytes = _make_png_bytes(100, defect=False)
    anom_bytes = _make_png_bytes(200, defect=True)
    corrupt_bytes = b"\x89PNG\r\n\x1a\ncorrupted-payload"
    unsupported_bytes = b"plain text not an image"

    r_batch = client.post(
        "/api/v1/batches",
        data={"name": "mixed_5_accept", "model_id": model_id},
        files=[
            ("files", ("normal_a.png", normal_bytes, "image/png")),
            ("files", ("anom_b.png", anom_bytes, "image/png")),
            ("files", ("normal_a_dup.png", normal_bytes, "image/png")),
            ("files", ("corrupt_c.png", corrupt_bytes, "image/png")),
            ("files", ("notes_d.txt", unsupported_bytes, "text/plain")),
        ],
    )
    assert r_batch.status_code == 201, r_batch.text
    batch_id = r_batch.json()["id"]

    # 3. Poll until terminal state
    import time

    bdata = {}
    deadline = time.time() + 30.0
    while time.time() < deadline:
        r_get = client.get(f"/api/v1/batches/{batch_id}")
        assert r_get.status_code == 200
        bdata = r_get.json()
        if bdata["status"] in ("completed", "completed_with_errors", "failed", "cancelled"):
            break
        time.sleep(0.3)

    assert bdata["total_items"] == 5
    # Verify accounting equation: succeeded + failed == total_items
    assert bdata["succeeded_items"] + bdata["failed_items"] == bdata["total_items"]
    items = bdata.get("items", [])
    assert len(items) == 5

    # 4. Verify CSV and JSON export endpoints work and match item count
    r_exp = client.get(f"/api/v1/batches/{batch_id}/export/csv")
    assert r_exp.status_code == 200
    lines = [ln for ln in r_exp.text.splitlines() if ln.strip()]
    assert len(lines) == 6  # header + 5 items

    r_exp_json = client.get(f"/api/v1/batches/{batch_id}/export/json")
    assert r_exp_json.status_code == 200
    exported_json = json.loads(r_exp_json.text)
    assert len(exported_json.get("items", [])) == 5

    # 5. If an inspection succeeded, verify review persistence across retrieval
    succeeded = [it for it in items if it.get("inspection_id")]
    if succeeded:
        insp_id = succeeded[0]["inspection_id"]
        r_rev = client.patch(
            f"/api/v1/inspections/{insp_id}/review",
            json={"human_decision": "approved_normal", "review_notes": "acceptance check"},
        )
        assert r_rev.status_code == 200
        r_check = client.get(f"/api/v1/inspections/{insp_id}")
        assert r_check.status_code == 200
        assert r_check.json()["human_decision"] == "approved_normal"
        assert r_check.json()["review_notes"] == "acceptance check"

    # 6. Verify health endpoint reports ok
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert json.loads(r_health.text).get("status") == "ok"
