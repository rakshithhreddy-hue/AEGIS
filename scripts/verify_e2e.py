"""Automated live browser E2E verification for AEGIS — Spatial Intelligence.

Runs against real local FastAPI backend (127.0.0.1:8000) and Vite frontend (localhost:5173)
using isolated storage in F:\\ENGINEERING PROJECTS\\AEGIS\\.cache\\e2e_root and the host's
installed Microsoft Edge browser (zero browser binary download).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

AEGIS_ROOT = Path(r"F:\ENGINEERING PROJECTS\AEGIS")
E2E_ROOT = AEGIS_ROOT / ".cache" / "e2e_root"
SAMPLES = E2E_ROOT / "sample_images"
SHOTS = AEGIS_ROOT / "docs" / "evidence" / "e2e"
BASE_URL = "http://127.0.0.1:5173"


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    failed_requests: list[str] = []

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
                if res.status >= 400 and "corrupt" not in res.url
                else None
            ),
        )

        # 1. Load app & verify System tab
        page.goto(BASE_URL, wait_until="domcontentloaded")
        page.get_by_text("API ONLINE").wait_for(timeout=15000)
        page.get_by_test_id("nav-system").click()
        page.get_by_text("RAM AVAILABLE", exact=False).wait_for(timeout=10000)
        page.screenshot(path=str(SHOTS / "01_system.png"), full_page=True)

        # 2. MODELS tab: train a real model on 4 normal references
        page.get_by_test_id("nav-models").click()
        page.wait_for_timeout(300)
        page.locator("#model-name").fill("E2E Metal Padim")
        page.locator("#model-refs").set_input_files(
            [str(SAMPLES / f"ref_{i}.png") for i in range(4)]
        )
        page.get_by_role("button", name="Create & Fit Model").click()
        page.get_by_text("E2E Metal Padim").first.wait_for(timeout=15000)
        page.screenshot(path=str(SHOTS / "02_models.png"), full_page=True)

        # Activate the newly trained model if button visible
        activate_btn = page.get_by_role("button", name="Activate")
        if activate_btn.count() > 0:
            activate_btn.first.click()
            page.wait_for_timeout(500)

        # 3. INSPECT tab: upload defect image, run genuine inference, verify evidence & review note
        page.get_by_test_id("nav-inspect").click()
        page.wait_for_timeout(300)
        page.locator("#inspect-file").set_input_files(str(SAMPLES / "defect_sample.png"))
        page.get_by_role("button", name="Inspect Image").click()
        page.wait_for_selector("img", timeout=15000)
        page.wait_for_timeout(500)
        inspect_text = page.inner_text("body")
        assert any(
            k in inspect_text.upper() for k in ("ANOMALOUS", "UNCERTAIN", "NORMAL")
        ), "Inspect tab missing reliability state"
        page.screenshot(path=str(SHOTS / "03_inspect_defect.png"), full_page=True)

        # Save human review note if review form is present
        decision_sel = page.locator("#review-decision")
        if decision_sel.count() > 0:
            decision_sel.select_option("confirmed_anomaly")
            page.locator("#review-notes").fill("E2E verified synthetic defect region.")
            page.get_by_role("button", name="Save Review Decision").click()
            page.get_by_text("Review saved.").wait_for(timeout=5000)

        # Switch artifact views if buttons exist
        for view_label in ("Heatmap", "Mask", "Original", "Overlay"):
            btn = page.get_by_role("button", name=view_label, exact=True)
            if btn.count() > 0:
                btn.first.click()
                page.wait_for_timeout(150)

        # 4. DATASETS tab: register isolated dataset & view manifest
        page.get_by_test_id("nav-datasets").click()
        page.wait_for_timeout(300)
        page.locator("#ds-name").fill("e2e_surface")
        page.locator("#ds-version").fill("1.0.0")
        page.locator("#ds-license").fill("synthetic")
        page.locator("#ds-path").fill("e2e_surface")
        page.get_by_role("button", name="Register & Validate Dataset").click()
        page.get_by_text("registered (8 items").wait_for(timeout=10000)
        page.get_by_role("button", name="Manifest").first.click()
        page.get_by_text("Manifest — e2e_surface").wait_for(timeout=5000)
        page.screenshot(path=str(SHOTS / "04_datasets.png"), full_page=True)

        # Verify traversal rejection in UI
        page.locator("#ds-name").fill("evil")
        page.locator("#ds-path").fill("../../outside")
        page.get_by_role("button", name="Register & Validate Dataset").click()
        page.wait_for_timeout(400)
        assert page.locator(".banner-err").count() > 0, "Expected error banner for traversal path"

        # 5. BENCHMARKS tab: run real dataset benchmark on 'val' split with Youden J
        page.get_by_test_id("nav-benchmarks").click()
        page.wait_for_timeout(300)
        page.locator("#bm-name").fill("E2E Val Benchmark")
        page.locator("#bm-split").select_option("val")
        page.locator("#bm-cal").select_option("youden")
        page.get_by_role("button", name="Run Real Dataset Benchmark").click()
        page.get_by_text("E2E Val Benchmark").first.wait_for(timeout=15000)
        page.screenshot(path=str(SHOTS / "05_benchmarks.png"), full_page=True)

        # 6. BATCH tab: mixed valid + corrupt image -> completed_with_errors
        page.get_by_test_id("nav-batch").click()
        page.wait_for_timeout(300)
        page.locator("#batch-name").fill("E2E Mixed Batch")
        page.locator("#batch-files").set_input_files(
            [
                str(SAMPLES / "normal_sample.png"),
                str(SAMPLES / "corrupt.png"),
                str(SAMPLES / "defect_sample.png"),
            ]
        )
        page.get_by_role("button", name="Start Batch Inspection").click()
        page.get_by_text("completed_with_errors").first.wait_for(timeout=15000)
        page.screenshot(path=str(SHOTS / "06_batch.png"), full_page=True)

        # 7. HISTORY tab: confirm persistence & reload check
        page.get_by_test_id("nav-history").click()
        page.wait_for_timeout(400)
        assert "defect_sample.png" in page.inner_text("body"), "History missing defect_sample.png"
        page.screenshot(path=str(SHOTS / "07_history.png"), full_page=True)

        # Hard reload to verify SQLite persistence
        page.reload(wait_until="domcontentloaded")
        page.get_by_text("API ONLINE").wait_for(timeout=15000)
        page.get_by_test_id("nav-datasets").click()
        page.wait_for_timeout(400)
        assert "e2e_surface" in page.inner_text("body"), "Dataset not persisted after reload"
        page.get_by_test_id("nav-benchmarks").click()
        page.wait_for_timeout(400)
        assert "E2E Val Benchmark" in page.inner_text("body"), "Benchmark not persisted after reload"

        browser.close()

    # Ignore expected 400 from intentional traversal test
    unexpected_http = [r for r in failed_requests if not r.startswith("400 ")]
    report = {
        "console_errors": console_errors,
        "unexpected_http_errors": unexpected_http,
        "all_failed_requests": failed_requests,
        "screenshots": sorted(p.name for p in SHOTS.glob("*.png")),
    }
    (SHOTS / "e2e_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if console_errors or unexpected_http:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
