# AEGIS — Live Progress Tracker

- **Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
- **Last Checkpoint**: `2026-12-19T19:12+05:30`
- **Current Phase**: Phase 3 — Live E2E Verified, Neural CPU Verified, Spatial Viewer & Model Lifecycle Hardened
- **Verified Mandatory Requirement Progress**: **11 / 13 = 84.6%** (up from recovery baseline; remaining 2 partial items are genuine industrial dataset benchmarking and ResNet18 weight caching)

## Verified Command Results
- **Ruff (`.\backend\.venv\Scripts\ruff.exe check backend/src backend/tests`)**: **EXIT 0** (`All checks passed!`)
- **Pytest (`.\backend\.venv\Scripts\pytest.exe backend/tests -v`)**: **EXIT 0** (**15 passed, 0 failed, 0 skipped, 1 warning** in 14.82s)
- **Frontend Production Build (`npm run build` / `tsc -b && vite build`)**: **EXIT 0** (`dist/assets/index-DEXTbdZn.js`, built in 892ms)
- **Live Browser E2E (`scripts/verify_e2e.py` via Microsoft Edge headless, isolated `AEGIS_ROOT=.cache/e2e_root`)**: **7/7 tabs exercised and screenshots saved** under `docs/evidence/e2e/` (`01_system.png` .. `07_history.png`), **0 unexpected HTTP errors**.
- **MobileNetV3-Small Neural CPU Benchmark (`mobilenet_v3_small_v1`)**:
  - Official ImageNet weights cached strictly inside `F:\ENGINEERING PROJECTS\AEGIS\.cache\torch\hub\checkpoints\mobilenet_v3_small-047dcff4.pth`
  - Output tensor: `(16, 16, 64)` `float32`, finite=`True`, device=`cpu`
  - Warm CPU latency: **19.6 ms** (normal) / **48.0 ms** (defect) (cold download+first run: 44.7s)
  - Separation: normal `9.1581` vs defect `26.4258` (**2.89×**)
  - Process RSS: `114.8 MB` start → `384.4 MB` loaded → `387.4 MB` peak (**+272.6 MB delta**)

## Defects Found & Fixed in This Session
1. **`frontend/src/App.tsx` (React bug caught by live E2E)**: `useEffect([activeInspection])` reset `reviewMsg` back to `null` immediately after `handleSaveReview()` called `setActiveInspection(updated)`. Fixed dependency to `[activeInspection?.id]`.
2. **`frontend/index.html` (Console 404 caught by live E2E)**: Added inline SVG favicon to eliminate spurious `favicon.ico` 404 console error.
3. **`backend/src/aegis/engines/ingestion.py` (UX/leakage caught by `06_batch.png`)**: Replaced raw Pillow `UnidentifiedImageError` (`<_io.BytesIO object at 0x...>`) with a clean user-facing error message. Verified by `test_clean_corrupt_image_error_message`.
4. **`backend/src/aegis/engines/evaluation.py` (Precision bug caught by `05_benchmarks.png`)**: `select_validation_threshold()` rounded thresholds to 4 decimals before confusion-matrix evaluation, which could push a separating threshold slightly above a true anomaly score and drop recall from `1.0` to `0.5`. Now returns exact float threshold; verified by `test_youden_threshold_precision_no_rounding_drop`.

## Enhancements Completed in This Session
- Created root-level [AGENTS.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/AGENTS.md) with permanent operating rules.
- Added automated Playwright E2E script [scripts/verify_e2e.py](file:///F:/ENGINEERING%20PROJECTS/AEGIS/scripts/verify_e2e.py) (uses host Microsoft Edge, zero browser binary download, isolated `.cache/e2e_root`).
- Added model deactivation lifecycle (`deactivate_model()`, `POST /api/v1/models/{id}/deactivate`, `api.deactivateModel()`, and `Deactivate` UI button in Models tab).
- Enhanced Spatial Investigation viewer in `frontend/src/App.tsx`: `1.0x–3.0x` zoom controls, `Reset`, side-by-side `Compare Original` view, and interactive `Detected Regions` row selection highlighting.
- Added validation-only threshold promotion (`POST /api/v1/benchmarks/{id}/apply-threshold`, `api.applyBenchmarkThreshold()`, `Apply Thr` button in `BenchmarksTab.tsx`) with guard rejecting held-out `test`-split thresholds and preserving `score_is_calibrated = False`.

## Remaining Work / Exact Next Task
1. Download/verify `resnet18_v1` weights when free RAM permits (>2 GB recommended; currently `1.46 GB` free).
2. Register and benchmark against a real, permitted public industrial anomaly dataset (e.g., VisA or MVTec AD subset) with pixel-level masks and record genuine industrial metrics separately from synthetic test metrics.
