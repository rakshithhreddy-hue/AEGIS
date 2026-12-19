# AEGIS — Requirement Traceability Matrix

- **Mandatory Requirement Baseline**: 13 requirements (`REQ-01` through `REQ-13`)
- **Verified**: **11 / 13 (84.6%)**
- **Partially Verified**: **2 / 13** (`REQ-04` ResNet18 uncached; `REQ-08` real industrial dataset benchmark pending)
- **Critical / High Open Defects**: `0`

| Req ID | Description | Implementation | Tests / Evidence | Status |
|---|---|---|---|---|
| REQ-01 | Safe static-image ingestion & clean errors | `backend/src/aegis/engines/ingestion.py` | `test_ingestion_valid_and_invalid`, `test_clean_corrupt_image_error_message` | VERIFIED |
| REQ-02 | Image quality intelligence & gating | `backend/src/aegis/engines/quality.py` | `test_quality_gate_detects_bad_images` | VERIFIED |
| REQ-03 | Preprocessing & inverse coordinate mapping | `backend/src/aegis/engines/preprocessing.py` | `test_preprocessing_inverse_coordinate_mapping` | VERIFIED |
| REQ-04 | Pluggable feature extraction (texture + neural) | `backend/src/aegis/engines/features.py` | `multiscale_texture_v1` + `mobilenet_v3_small_v1` CPU verified (2.89× separation, 19.6ms warm, +272.6 MB RSS) | PARTIALLY VERIFIED (`resnet18_v1` weights not yet cached) |
| REQ-05 | Normal-reference anomaly detectors | `backend/src/aegis/engines/anomaly.py` | `test_padim_and_patchcore_detect_synthetic_defect` | VERIFIED |
| REQ-06 | Spatial localisation & investigation UI | `backend/src/aegis/engines/spatial.py`, `frontend/src/App.tsx` | `test_full_api_workflow_train_inspect_artifacts`, `03_inspect_defect.png` + zoom/compare/region highlight | VERIFIED |
| REQ-07 | Reliability states & human review notes | `backend/src/aegis/services/inspection.py`, `frontend/src/App.tsx` | `test_model_lifecycle_integrity_and_review`, live E2E review save verified | VERIFIED |
| REQ-08 | Evaluation, threshold calibration & industrial benchmarks | `backend/src/aegis/engines/evaluation.py`, `api/routes.py` | `test_evaluation_and_calibration`, `test_real_dataset_benchmark_and_manifest`, `test_youden_threshold_precision_no_rounding_drop` | PARTIALLY VERIFIED (pipeline verified; real permitted industrial dataset benchmark pending) |
| REQ-09 | Dataset manifests & leakage detection | `backend/src/aegis/engines/datasets.py`, `api/routes.py` | `test_dataset_manifest_and_leakage`, `test_dataset_and_benchmark_api_endpoints`, `04_datasets.png` | VERIFIED |
| REQ-10 | Model lifecycle, SHA-256 integrity & path confinement | `core/paths.py`, `db/models.py`, `services/models.py` | `test_path_confinement_blocks_traversal`, `test_model_lifecycle_integrity_and_review` (incl. deactivate) | VERIFIED |
| REQ-11 | Live 7-tab React/TypeScript/Vite frontend | `frontend/src/App.tsx`, `BatchTab.tsx`, `DatasetsTab.tsx`, `BenchmarksTab.tsx` | `tsc -b && vite build` + `scripts/verify_e2e.py` (7/7 screenshots, 0 unexpected HTTP errors) | VERIFIED |
| REQ-12 | Bounded sequential batch runner & exports | `backend/src/aegis/services/batch.py`, `api/routes.py` | `test_batch_partial_failure_export_and_recovery`, `06_batch.png` | VERIFIED |
| REQ-13 | Governance, AGENTS.md, defects & handover | `AGENTS.md`, `docs/handovers/*`, `docs/quality/DEFECT_REGISTER.md` | Git status/log verified | VERIFIED |
