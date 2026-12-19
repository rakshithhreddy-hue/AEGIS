# AEGIS — Requirement Traceability Matrix

| Req ID | Implementation | Tests / Evidence | Status |
|---|---|---|---|
| REQ-01 | `backend/src/aegis/engines/ingestion.py` | `test_ingestion_valid_and_invalid` | VERIFIED |
| REQ-02 | `backend/src/aegis/engines/quality.py` | `test_quality_gate_detects_bad_images` | VERIFIED |
| REQ-03 | `backend/src/aegis/engines/preprocessing.py` | `test_preprocessing_inverse_coordinate_mapping` | VERIFIED |
| REQ-04 | `backend/src/aegis/engines/features.py` | `test_padim_and_patchcore_detect_synthetic_defect`, `/api/v1/models/extractors`, `torch 2.16.0+cpu` import | PARTIAL (`multiscale_texture_v1` verified; neural weights not yet cached/tested in live inference) |
| REQ-05 | `backend/src/aegis/engines/anomaly.py` | `test_padim_and_patchcore_detect_synthetic_defect` | VERIFIED |
| REQ-06 | `backend/src/aegis/engines/spatial.py` | `test_padim_and_patchcore_detect_synthetic_defect`, `test_full_api_workflow_train_inspect_artifacts` | VERIFIED |
| REQ-07 | `backend/src/aegis/services/inspection.py` | `test_full_api_workflow_train_inspect_artifacts`, `test_model_lifecycle_integrity_and_review` | VERIFIED (includes reliability states, human review notes, untrained/missing model rejection) |
| REQ-08 | `backend/src/aegis/engines/evaluation.py`, `api/routes.py` | `test_evaluation_and_calibration`, `test_real_dataset_benchmark_and_manifest` | VERIFIED (API + persistence + `val`-only tuning guard) |
| REQ-09 | `backend/src/aegis/engines/datasets.py`, `api/routes.py` | `test_dataset_manifest_and_leakage`, `test_dataset_and_benchmark_api_endpoints`, `test_real_dataset_benchmark_and_manifest` | VERIFIED (manifest, duplicate/leakage detection, path confinement) |
| REQ-10 | `backend/src/aegis/core/paths.py`, `db/models.py`, `services/models.py` | `test_path_confinement_blocks_traversal`, `test_sanitize_filename`, `test_model_lifecycle_integrity_and_review` | VERIFIED (includes SHA-256 artifact integrity guard & safe SQLite column migrations) |
| REQ-11 | `frontend/src/App.tsx`, `BatchTab.tsx`, `DatasetsTab.tsx`, `BenchmarksTab.tsx`, `api.ts`, `types.ts` | `npm run build` (`tsc -b && vite build`) | PARTIAL (7-tab build & type-check verified; live Playwright E2E pending) |
| REQ-12 | `backend/src/aegis/services/batch.py`, `api/routes.py` | `test_batch_partial_failure_export_and_recovery` | VERIFIED (sequential `Semaphore(1)`, JSON/CSV export, restart recovery) |
| REQ-13 | `docs/handovers/*`, `docs/quality/DEFECT_REGISTER.md`, Git | `git status`, `git log` | VERIFIED (local commit only; push awaits user approval) |
