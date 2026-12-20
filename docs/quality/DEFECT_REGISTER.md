# AEGIS — Defect Register

| ID | Area | Severity | Description | Resolution / Status |
|---|---|---|---|---|
| DEF-001 | `backend/src/aegis/services/inspection.py` | Medium | `run_inspection()` evaluated quality-gate abstention before verifying that a requested `model_id` exists and is `ready`. | **FIXED** (commit `162763e`). |
| DEF-002 | `backend/tests/test_lifecycle_batch_and_neural.py` | Low | Synthetic `_make_png(seed)` had `std=8.8 < 10.0`, failing quality gate unpredictably. | **FIXED** (commit `162763e`). |
| DEF-003 | `backend/src/aegis/engines/features.py:226` | Low | Bare `except Exception: pass` triggered Ruff `S110`. | **FIXED** (commit `162763e`). |
| DEF-004 | `backend/src/aegis/api/routes.py` | Low | `run_benchmark_on_dataset` ran inference before rejecting `calibration_method` on `test` split. | **FIXED** (commit `162763e`). |
| DEF-005 | `backend/tests/*.py` | Info | 4 unsorted import blocks flagged by Ruff `I001`. | **FIXED** (commit `162763e`). |
| DEF-006 | `frontend/src/App.tsx` | Medium | `useEffect([activeInspection])` cleared `reviewMsg` immediately after `handleSaveReview()` updated `activeInspection`, hiding `"Review saved."` confirmation. Caught by live Playwright E2E. | **FIXED** — changed dependency to `[activeInspection?.id]`. |
| DEF-007 | `frontend/index.html` | Low | Missing favicon caused 404 console error on page load. Caught by live Playwright E2E. | **FIXED** — added inline SVG favicon. |
| DEF-008 | `backend/src/aegis/engines/ingestion.py` | Low | `UnidentifiedImageError` leaked `<_io.BytesIO object at 0x...>` memory address into API/UI error messages. Caught by `06_batch.png`. | **FIXED** — clean error message; verified by `test_clean_corrupt_image_error_message`. |
| DEF-009 | `backend/src/aegis/engines/evaluation.py` | Medium | `select_validation_threshold()` rounded threshold to 4 decimals before confusion-matrix evaluation, causing separating thresholds to occasionally drop recall from `1.0` to `0.5`. Caught by `05_benchmarks.png`. | **FIXED** — preserves exact float threshold; verified by `test_youden_threshold_precision_no_rounding_drop`. |
| DEF-010 | `backend/src/aegis/engines/features.py` | Open | `mobilenet_v3_small_v1` weights cached & verified on CPU; `resnet18_v1` weights not yet cached or benchmarked (deferred due to `1.46 GB` free RAM). | **OPEN** — defer until free RAM headroom permits (>2 GB). |
| DEF-011 | `backend/src/aegis/engines/anomaly.py` | Low | `PaDiM-lite` in-sample reference threshold on tiny reference sets (`n=4`) is tight, leading to wide binary masks on uncalibrated inspections until a validation threshold is applied. | **MITIGATED** — added `POST /api/v1/benchmarks/{id}/apply-threshold` (`val`-only) + `Apply Thr` UI button in `BenchmarksTab.tsx`. |
| DEF-012 | `backend/.venv` | Info | Starlette emits `StarletteDeprecationWarning` for `httpx` with `TestClient`. | **OPEN (non-blocking)**. |
| DEF-013 | `backend/src/aegis/engines/evaluation.py` | Medium | `compute_pro_auc()` previously lacked validation for `max_fpr` `(0, 1]`, `num_thresholds >= 2`, 2D shape, `np.isfinite`, and `(0.0, 0.0)` origin insertion. | **FIXED** (Phase 5b) — verified by `test_pro_auc_edge_cases_and_validation`. |
| DEF-014 | `backend/src/aegis/engines/structural.py` | Low | `extract_components()` / `StructuralLayoutChecker` lacked RGB shape validation, `fg_mode` validation, and configurable `fg_mode`. | **FIXED** (Phase 5b) — verified by `test_structural_checker_scale_lighting_and_errors`. |
