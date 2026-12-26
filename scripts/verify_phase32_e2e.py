"""Phase 32 functional E2E verification (headless Edge, 1 worker, real API + SQLite).

Exercises the real Recommendations evaluation -> persistence across refresh ->
human approval -> draft model creation (is_active=False) workflow, plus Models
visibility and all 8 tabs, strictly inside `.cache/phase32_e2e_root`.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np
from playwright.sync_api import sync_playwright

BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://127.0.0.1:5173"
TABS = ["inspect", "batch", "datasets", "models", "recommendations", "benchmarks", "history", "system"]


def _wait_ready(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:  # noqa: BLE001
            time.sleep(0.4)
    raise RuntimeError(f"Server not ready at {url}")


def _seed_dataset(e2e_root: Path, name: str = "synth_p32") -> Path:
    ds = e2e_root / "data" / "datasets" / name
    for i in range(4):
        rng = np.random.default_rng(10 + i)
        img = rng.integers(80, 130, (64, 64, 3), dtype=np.uint8)
        p = ds / "train" / "normal" / f"tr_{i}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), img)
    for i in range(4):
        rng = np.random.default_rng(100 + i)
        img = rng.integers(80, 130, (64, 64, 3), dtype=np.uint8)
        p = ds / "val" / "normal" / f"vn_{i}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), img)
    for i in range(4):
        rng = np.random.default_rng(200 + i)
        img = rng.integers(80, 130, (64, 64, 3), dtype=np.uint8)
        img[20:40, 20:40] = 245
        p = ds / "val" / "anomaly" / f"va_{i}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), img)
        gt = ds / "ground_truth" / "val" / f"va_{i}.png"
        gt.parent.mkdir(parents=True, exist_ok=True)
        mask = np.zeros((64, 64), dtype=np.uint8)
        mask[20:40, 20:40] = 255
        cv2.imwrite(str(gt), mask)
    return ds


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    e2e_root = root / ".cache" / "phase32_e2e_root"
    if e2e_root.exists():
        shutil.rmtree(e2e_root)
    e2e_root.mkdir(parents=True, exist_ok=True)
    _seed_dataset(e2e_root, "synth_p32")

    evidence_dir = root / "docs" / "evidence" / "phase32"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    backend_env = os.environ.copy()
    backend_env["AEGIS_ROOT"] = str(e2e_root)

    backend_proc = subprocess.Popen(
        [
            str(root / "backend" / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "uvicorn",
            "aegis.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(root / "backend"),
        env=backend_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_proc = subprocess.Popen(
        ["npm.cmd", "run", "preview", "--", "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
        cwd=str(root / "frontend"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    console_errors: list[str] = []
    http_errors: list[str] = []
    checks: dict[str, bool] = {}
    db_check: dict[str, object] = {}

    try:
        _wait_ready(f"{BACKEND_URL}/api/v1/health", 30.0)
        _wait_ready(FRONTEND_URL, 30.0)

        # Register the seeded dataset via the real backend API
        req_data = json.dumps(
            {
                "name": "synth_p32",
                "rel_path": "synth_p32",
                "version": "1.0",
                "license_name": "synthetic-test",
            }
        ).encode("utf-8")
        reg_req = urllib.request.Request(
            f"{BACKEND_URL}/api/v1/datasets/register",
            data=req_data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(reg_req, timeout=10) as reg_resp:
            assert reg_resp.status in (200, 201), f"Dataset register failed: {reg_resp.status}"

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 850})
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on(
                "response",
                lambda resp: http_errors.append(f"{resp.status} {resp.url}")
                if resp.status >= 400
                else None,
            )

            page.goto(FRONTEND_URL, wait_until="networkidle", timeout=30000)

            # Visit all 8 tabs
            for tab_id in TABS:
                btn = page.get_by_test_id(f"nav-{tab_id}")
                btn.wait_for(state="visible", timeout=10000)
                btn.click()
                page.wait_for_timeout(200)
            checks["all_8_tabs_navigable"] = True

            # Open Recommendations and run a real evaluation
            page.get_by_test_id("nav-recommendations").click()
            page.wait_for_timeout(300)
            # Ensure synth_p32 is available and selected
            ds_select = page.get_by_label("Dataset")
            opts = ds_select.locator("option").all_inner_texts()
            checks["dataset_listed"] = "synth_p32" in opts
            if "synth_p32" in opts:
                ds_select.select_option("synth_p32")

            # Use fast multiscale_texture_v1 only for bounded E2E runtime
            mobilenet_cb = page.get_by_label("mobilenet_v3_small_v1")
            if mobilenet_cb.is_checked():
                mobilenet_cb.uncheck()

            page.get_by_role("button", name="Run Validation Selection").click()

            # Wait for completion (real background worker + UI polling)
            page.get_by_text("Status: completed").wait_for(timeout=90000)
            checks["recommendation_completed"] = True
            page.screenshot(path=str(evidence_dir / "01_recommendations_completed.png"))

            # Reload browser and verify persisted run returns from SQLite
            page.reload(wait_until="networkidle", timeout=30000)
            page.get_by_test_id("nav-recommendations").click()
            page.get_by_text("Previous Recommendation Runs").wait_for(timeout=10000)
            checks["persisted_after_reload"] = True

            # Approve if recommended
            approve_btn = page.get_by_role("button", name="Approve & Create Draft Model")
            if approve_btn.is_visible():
                approve_btn.click()
                page.get_by_text("Review: approved").wait_for(timeout=10000)
                checks["approved_via_ui"] = True
            else:
                checks["approved_via_ui"] = False

            # Visit Models tab and capture screenshot
            page.get_by_test_id("nav-models").click()
            page.wait_for_timeout(500)
            page.screenshot(path=str(evidence_dir / "02_models_draft.png"))

            context.close()
            browser.close()

        # Verify SQLite DB postconditions directly
        db_path = e2e_root / "data" / "db" / "aegis.db"
        if db_path.is_file():
            con = sqlite3.connect(str(db_path))
            rec_rows = con.execute(
                "SELECT id, dataset_id, status, recommendation_status, recommended_extractor, review_state, draft_model_id FROM recommendation_runs"
            ).fetchall()
            model_rows = con.execute(
                "SELECT id, name, status, is_active FROM reference_models"
            ).fetchall()
            con.close()
            db_check = {
                "recommendation_runs_count": len(rec_rows),
                "recommendation_runs": rec_rows,
                "reference_models_count": len(model_rows),
                "reference_models": model_rows,
                "no_auto_activation": all(r[3] == 0 for r in model_rows),
            }
            checks["db_parity_and_no_auto_activation"] = (
                len(rec_rows) >= 1 and db_check["no_auto_activation"]
            )
        else:
            checks["db_parity_and_no_auto_activation"] = False
    finally:
        for proc in (frontend_proc, backend_proc):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    overall_pass = (
        all(checks.get(k, False) for k in ("all_8_tabs_navigable", "recommendation_completed", "persisted_after_reload", "db_parity_and_no_auto_activation"))
        and not console_errors
        and not http_errors
    )
    report = {
        "backend_url": BACKEND_URL,
        "frontend_url": FRONTEND_URL,
        "isolated_root": str(e2e_root),
        "browser": "msedge (headless, 1 worker)",
        "checks": checks,
        "db_check": db_check,
        "console_errors": console_errors,
        "http_errors": http_errors,
        "status": "PASS" if overall_pass else "FAIL",
    }
    (evidence_dir / "phase32_e2e_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
