"""Low-resource Phase 31 live Playwright E2E verification (1 headless Edge worker, 8 tabs).

Runs against an isolated AEGIS_ROOT inside `.cache/phase31_e2e_root` using the real
FastAPI backend (`127.0.0.1:8000`) and Vite preview (`127.0.0.1:5173`).
Never modifies production data.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://127.0.0.1:5173"
TABS = [
    ("inspect", "Inspect"),
    ("batch", "Batch"),
    ("datasets", "Datasets"),
    ("models", "Models"),
    ("recommendations", "Recommendations"),
    ("benchmarks", "Benchmarks"),
    ("history", "History"),
    ("system", "System"),
]


def _wait_ready(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    raise RuntimeError(f"Server did not become ready at {url}")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    e2e_root = root / ".cache" / "phase31_e2e_root"
    if e2e_root.exists():
        shutil.rmtree(e2e_root)
    e2e_root.mkdir(parents=True, exist_ok=True)

    evidence_dir = root / "docs" / "evidence" / "phase31"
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
    visited_tabs: list[str] = []
    rec_checks: dict[str, bool] = {}

    try:
        _wait_ready(f"{BACKEND_URL}/api/v1/health", timeout_s=30.0)
        _wait_ready(FRONTEND_URL, timeout_s=30.0)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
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

            for tab_id, tab_label in TABS:
                btn = page.get_by_test_id(f"nav-{tab_id}")
                btn.wait_for(state="visible", timeout=10000)
                btn.click()
                page.wait_for_timeout(400)
                visited_tabs.append(tab_label)

                if tab_id == "inspect":
                    page.screenshot(path=str(evidence_dir / "02_inspect.png"))
                elif tab_id == "recommendations":
                    rec_checks["heading_visible"] = page.get_by_role(
                        "heading", name="Adaptive Feature-Extractor Recommendations"
                    ).is_visible()
                    rec_checks["dataset_select_visible"] = page.get_by_label("Dataset").is_visible()
                    rec_checks["policy_select_visible"] = page.get_by_label(
                        "Inspection Policy"
                    ).is_visible()
                    rec_checks["run_button_visible"] = page.get_by_role(
                        "button", name="Run Validation Selection"
                    ).is_visible()
                    page.screenshot(path=str(evidence_dir / "01_recommendations.png"))
                elif tab_id == "system":
                    page.screenshot(path=str(evidence_dir / "03_system.png"))

            context.close()
            browser.close()
    finally:
        for proc in (frontend_proc, backend_proc):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    report = {
        "backend_url": BACKEND_URL,
        "frontend_url": FRONTEND_URL,
        "isolated_root": str(e2e_root),
        "browser": "msedge (headless, 1 worker)",
        "visited_tabs": visited_tabs,
        "recommendations_checks": rec_checks,
        "console_errors": console_errors,
        "http_errors": http_errors,
        "status": "PASS"
        if (
            len(visited_tabs) == len(TABS)
            and all(rec_checks.values())
            and not console_errors
            and not http_errors
        )
        else "FAIL",
    }
    (evidence_dir / "phase31_e2e_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
