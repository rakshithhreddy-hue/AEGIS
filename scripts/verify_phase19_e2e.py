"""Phase 19 live Playwright E2E verification for novelty badge UI states.

Runs strictly inside `F:\\ENGINEERING PROJECTS\\AEGIS\\.cache\\phase19_e2e_root`
using real SQLite + FastAPI backend + Vite preview server + host Microsoft Edge.
Verifies all 4 novelty badge UI states (`unavailable`, `normal_range`, `warning` +
`MODEL DISAGREEMENT`, `error`) without modifying production data or mocking HTTP.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
from aegis.core import config as config_mod
from aegis.db.models import Base, ReferenceModelRecord
from aegis.db.session import _apply_safe_column_migrations
from aegis.engines.anomaly import create_detector
from aegis.engines.features import get_feature_extractor
from aegis.engines.novelty import LightweightNoveltyDetector, NoveltyCalibrationRecord
from aegis.engines.preprocessing import preprocess_image
from aegis.services.inspection import run_inspection
from PIL import Image
from playwright.sync_api import sync_playwright
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

AEGIS_ROOT = Path(r"F:\ENGINEERING PROJECTS\AEGIS")
E2E_ROOT = AEGIS_ROOT / ".cache" / "phase19_e2e_root"
SHOTS = AEGIS_ROOT / "docs" / "evidence" / "phase19_e2e"
BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://127.0.0.1:5173"


def _make_png(seed: int, defect: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.clip(rng.normal(130, 18, (128, 128, 3)), 0, 255).astype(np.uint8)
    if defect:
        img[40:80, 40:80] = (240, 20, 20)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="PNG")
    return buf.getvalue()


def _wait_http(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for {url}")


def _seed_isolated_db() -> dict[str, str]:
    if E2E_ROOT.exists():
        shutil.rmtree(E2E_ROOT)
    E2E_ROOT.mkdir(parents=True, exist_ok=True)
    os.environ["AEGIS_ROOT"] = str(E2E_ROOT)
    config_mod._settings = None
    settings = config_mod.get_settings()
    for d in (
        settings.db_dir,
        settings.uploads_dir,
        settings.derived_dir,
        settings.models_dir,
        settings.reports_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    engine = create_engine(settings.db_url, future=True)
    Base.metadata.create_all(bind=engine)
    _apply_safe_column_migrations(engine)
    Session = sessionmaker(bind=engine, future=True)

    ext = get_feature_extractor("multiscale_texture_v1", grid_size=8)
    refs = []
    for seed in (1, 2, 3):
        arr = np.clip(np.random.default_rng(seed).normal(130, 18, (128, 128, 3)), 0, 255).astype(
            np.uint8
        )
        lb, _ = preprocess_image(arr, target_size=128)
        refs.append(ext.extract(lb))

    det = create_detector("patchcore_lite", {"max_memory_patches": 256})
    det.fit(refs)
    art_path = settings.models_dir / "e2e_p19_model.pkl"
    det.save(art_path)
    sha = hashlib.sha256(art_path.read_bytes()).hexdigest()

    nov = LightweightNoveltyDetector(novelty_ratio_threshold=2.0)
    nov.fit(refs)

    def _cal(cal_id: str, thr: float) -> NoveltyCalibrationRecord:
        return NoveltyCalibrationRecord(
            calibration_id=cal_id,
            primary_model_id="m_p19",
            feature_extractor="multiscale_texture_v1",
            detector_algorithm="patchcore_lite",
            product_category="e2e_synth",
            preprocessing_version="letterbox_v1",
            image_size=128,
            grid_size=8,
            reference_dataset="e2e_synth_val",
            validation_split="val",
            threshold_method="youden_j",
            threshold=thr,
            baseline_nn_distance=0.4,
            validation_metrics={"val_auroc": 1.0},
            calibrated_at="2026-12-21T20:15:00Z",
            experimental=True,
        ).with_fingerprint()

    class _BrokenNovelty:
        def score(self, _tensor):
            raise RuntimeError("e2e_simulated_failure")

    seeded: dict[str, str] = {}
    with Session() as db:
        model_rec = ReferenceModelRecord(
            id="m_p19",
            name="P19 E2E Model",
            algorithm="patchcore_lite",
            feature_extractor="multiscale_texture_v1",
            image_size=128,
            status="ready",
            is_active=True,
            artifact_path=art_path.relative_to(settings.data_dir).as_posix(),
            artifact_sha256=sha,
            reference_count=3,
            threshold=det.threshold,
            config_json=json.dumps({"grid_size": 8, "product_category": "e2e_synth"}),
        )
        db.add(model_rec)
        db.commit()

        r_unavail = run_inspection(
            db, settings, _make_png(10), "state_unavailable.png", model_id="m_p19"
        )
        r_normal = run_inspection(
            db,
            settings,
            _make_png(2),
            "state_normal_range.png",
            model_id="m_p19",
            product_category="e2e_synth",
            novelty_detector=nov,
            novelty_calibration=_cal("cal_p19_normal", thr=50.0),
        )
        r_warn = run_inspection(
            db,
            settings,
            _make_png(12),
            "state_warning.png",
            model_id="m_p19",
            threshold_override=float(det.threshold) * 5.0,
            product_category="e2e_synth",
            novelty_detector=nov,
            novelty_calibration=_cal("cal_p19_warn", thr=0.01),
        )
        r_err = run_inspection(
            db,
            settings,
            _make_png(13),
            "state_error.png",
            model_id="m_p19",
            product_category="e2e_synth",
            novelty_detector=_BrokenNovelty(),  # type: ignore[arg-type]
            novelty_calibration=_cal("cal_p19_err", thr=1.5),
        )
        seeded = {
            "unavailable": r_unavail.original_filename,
            "normal_range": r_normal.original_filename,
            "warning": r_warn.original_filename,
            "error": r_err.original_filename,
        }
        assert r_unavail.novelty_status == "unavailable"
        assert r_normal.novelty_status == "normal_range"
        assert r_warn.novelty_status == "warning"
        assert r_warn.primary_novelty_disagreement is True
        assert r_err.novelty_status == "error"

    engine.dispose()
    config_mod._settings = None
    return seeded


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    seeded = _seed_isolated_db()

    env = os.environ.copy()
    env["AEGIS_ROOT"] = str(E2E_ROOT)

    backend_proc = subprocess.Popen(
        [
            str(AEGIS_ROOT / "backend" / ".venv" / "Scripts" / "uvicorn.exe"),
            "aegis.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
            "--workers",
            "1",
        ],
        cwd=str(AEGIS_ROOT / "backend"),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_proc = subprocess.Popen(
        ["npm.cmd", "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
        cwd=str(AEGIS_ROOT / "frontend"),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    console_errors: list[str] = []
    failed_requests: list[str] = []
    verified_states: dict[str, str] = {}

    try:
        _wait_http(f"{BACKEND_URL}/api/v1/health", timeout_s=45.0)
        for ep in ("health", "models", "models/extractors", "datasets", "benchmarks", "batches", "inspections?limit=50", "system/hardware"):
            t_ep = time.perf_counter()
            with urllib.request.urlopen(f"{BACKEND_URL}/api/v1/{ep}", timeout=15.0) as r:
                body = r.read().decode("utf-8")
                print(f"EP /api/v1/{ep}: {r.status} ({(time.perf_counter()-t_ep)*1000:.0f}ms, {len(body)}B)")
        _wait_http(FRONTEND_URL, timeout_s=45.0)

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(viewport={"width": 1366, "height": 900})
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on(
                "response",
                lambda res: (
                    failed_requests.append(f"{res.status} {res.url}")
                    if res.status >= 400
                    else None
                ),
            )

            page.goto(FRONTEND_URL, wait_until="domcontentloaded")
            page.get_by_text("API ONLINE").wait_for(timeout=15000)
            # Wait until History count reflects the seeded 4 rows (Promise.all finished).
            page.get_by_test_id("nav-history").click()
            page.get_by_text("Inspection History (4)").wait_for(timeout=25000)

            checks = [
                ("unavailable", "NOVELTY: UNAVAILABLE", "01_novelty_unavailable.png"),
                ("normal_range", "NOVELTY: NORMAL RANGE (EXP.)", "02_novelty_normal_range.png"),
                ("warning", "EXPERIMENTAL NOVELTY WARNING", "03_novelty_warning.png"),
                ("error", "NOVELTY CHECK ERROR", "04_novelty_error.png"),
            ]
            for key, expected_badge, shot_name in checks:
                page.get_by_test_id("nav-history").click()
                page.get_by_text("Inspection History (4)").wait_for(timeout=10000)
                fname = seeded[key]
                row = page.locator("tr", has_text=fname).first
                row.wait_for(timeout=10000)
                row.get_by_role("button", name="Investigate").click()
                panel = page.get_by_test_id("novelty-panel")
                panel.wait_for(timeout=10000)
                text = panel.inner_text()
                assert expected_badge in text, f"Expected '{expected_badge}' in '{text}'"
                if key == "warning":
                    assert "MODEL DISAGREEMENT" in text, f"Missing MODEL DISAGREEMENT in '{text}'"
                    assert "distance ratio, not probability" in text, (
                        f"Missing non-probability disclaimer in '{text}'"
                    )
                if key == "error":
                    assert "e2e_simulated_failure" in text, f"Missing error detail in '{text}'"
                verified_states[key] = text
                page.screenshot(path=str(SHOTS / shot_name), full_page=True)

            browser.close()
    finally:
        for proc in (frontend_proc, backend_proc):
            if proc.poll() is None:
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )

    report = {
        "verified_states": verified_states,
        "console_errors": console_errors,
        "failed_requests": failed_requests,
        "screenshots": sorted(p.name for p in SHOTS.glob("*.png")),
    }
    (SHOTS / "phase19_e2e_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if console_errors or failed_requests:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
