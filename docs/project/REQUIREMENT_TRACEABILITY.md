# AEGIS — Requirement Traceability Matrix

| Req ID | Implementation | Tests | Status |
|---|---|---|---|
| REQ-01 | `backend/src/aegis/engines/ingestion.py` | `test_ingestion_valid_and_invalid` | IMPLEMENTED AND VERIFIED |
| REQ-02 | `backend/src/aegis/engines/quality.py` | `test_quality_gate_detects_bad_images` | IMPLEMENTED AND VERIFIED |
| REQ-03 | `backend/src/aegis/engines/preprocessing.py` | `test_preprocessing_inverse_coordinate_mapping` | IMPLEMENTED AND VERIFIED |
| REQ-04 | `backend/src/aegis/engines/features.py` | `test_padim_and_patchcore_detect_synthetic_defect` | IMPLEMENTED AND VERIFIED (baseline) |
| REQ-05 | `backend/src/aegis/engines/anomaly.py` | `test_padim_and_patchcore_detect_synthetic_defect` | IMPLEMENTED AND VERIFIED |
| REQ-06 | `backend/src/aegis/engines/spatial.py` | `test_padim_and_patchcore_detect_synthetic_defect`, `test_full_api_workflow_train_inspect_artifacts` | IMPLEMENTED AND VERIFIED |
| REQ-07 | `backend/src/aegis/services/inspection.py` | `test_full_api_workflow_train_inspect_artifacts` | IMPLEMENTED AND VERIFIED |
| REQ-08 | `backend/src/aegis/engines/evaluation.py` | `test_evaluation_and_calibration` | IN PROGRESS |
| REQ-09 | `backend/src/aegis/engines/datasets.py` | `test_dataset_manifest_and_leakage` | IN PROGRESS |
| REQ-10 | `backend/src/aegis/core/paths.py`, `db/models.py` | `test_path_confinement_blocks_traversal`, `test_sanitize_filename` | IMPLEMENTED AND VERIFIED |
| REQ-11 | `frontend/src/App.tsx`, `api.ts`, `types.ts` | `tsc -b && vite build` | IMPLEMENTED AND VERIFIED |
| REQ-12 | `docs/handovers/LIVE_PROGRESS.md`, Git | `git status`, `gh repo` | IN PROGRESS |
