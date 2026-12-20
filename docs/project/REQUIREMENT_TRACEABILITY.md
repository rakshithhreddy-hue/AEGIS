# AEGIS — Complete Requirement Traceability Matrix

- **Historical Milestone Baseline (preserved)**: `11 / 13` (`84.6%`) — see commit `04472f2`.
- **Expanded Industrial Mandatory Requirement Inventory**: **24 requirements (`AEGIS-REQ-01` .. `AEGIS-REQ-24`)**
- **Verified**: **19 / 24 (79.2%)**
- **Partially Verified**: **2 / 24** (`AEGIS-REQ-07` ResNet18 deferred at 1.10 GB free RAM; `AEGIS-REQ-13` real permitted industrial dataset subset not yet downloaded)
- **Not Started (Post-Dataset Research)**: **2 / 24** (`AEGIS-REQ-14` logical/structural anomaly models; `AEGIS-REQ-15` zero-shot / open-world unknown-anomaly discovery)
- **Implemented Unverified**: **1 / 24** (`AEGIS-REQ-23` clean-room fresh install test)
- **Critical / High Open Defects**: `0`

| Req ID | Description | Priority | Phase | Implementation | Tests / Evidence | Status |
|---|---|---|---|---|---|---|
| AEGIS-REQ-01 | Image-only scope & strict `F:\ENGINEERING PROJECTS\AEGIS` confinement | Mandatory | 0 | `AGENTS.md`, `core/paths.py`, `scripts/env.ps1` | `test_path_confinement_blocks_traversal` | VERIFIED |
| AEGIS-REQ-02 | Research & architecture baseline | Mandatory | 0 | `docs/research/RESEARCH_REPORT.md`, `docs/architecture/ARCHITECTURE.md` | Repo docs verified | VERIFIED |
| AEGIS-REQ-03 | Safe static-image ingestion & clean error handling | Mandatory | 0 | `engines/ingestion.py` | `test_ingestion_valid_and_invalid`, `test_clean_corrupt_image_error_message` | VERIFIED |
| AEGIS-REQ-04 | Objective image quality intelligence & gating | Mandatory | 0 | `engines/quality.py` | `test_quality_gate_detects_bad_images` | VERIFIED |
| AEGIS-REQ-05 | Aspect-preserving preprocessing & inverse coordinates | Mandatory | 0 | `engines/preprocessing.py` | `test_preprocessing_inverse_coordinate_mapping` | VERIFIED |
| AEGIS-REQ-06 | Handcrafted texture feature extractor | Mandatory | 0 | `engines/features.py` (`multiscale_texture_v1`) | `test_padim_and_patchcore_detect_synthetic_defect` | VERIFIED |
| AEGIS-REQ-07 | Pretrained neural feature extractors (CPU-safe, lazy) | Mandatory | 3 | `engines/features.py` (`mobilenet_v3_small_v1`, `resnet18_v1`) | `mobilenet_v3_small_v1` verified (2.89×, 19.6ms, +272.6 MB RSS); `resnet18_v1` deferred at `1.10 GB` free RAM | PARTIALLY VERIFIED |
| AEGIS-REQ-08 | Normal-reference anomaly detection (`padim_lite`, `patchcore_lite`) | Mandatory | 0 | `engines/anomaly.py` | `test_padim_and_patchcore_detect_synthetic_defect` | VERIFIED |
| AEGIS-REQ-09 | Spatial localisation (heatmap, overlay, mask, bboxes, regions) | Mandatory | 0 | `engines/spatial.py` | `test_full_api_workflow_train_inspect_artifacts`, `03_inspect_defect.png` | VERIFIED |
| AEGIS-REQ-10 | High-resolution overlap-aware tiling & Hann reconstruction | Mandatory | 4 | `engines/preprocessing.py` (`tile_image`, `stitch_tile_scores`) | `test_tiling_and_overlap_stitch_non_square` | VERIFIED |
| AEGIS-REQ-11 | Dataset manifests, SHA-256 integrity, duplicate & leakage detection | Mandatory | 2 | `engines/datasets.py`, `api/routes.py` | `test_dataset_manifest_and_leakage`, `04_datasets.png` | VERIFIED |
| AEGIS-REQ-12 | Image-level & pixel-level evaluation metrics + threshold stability | Mandatory | 4 | `engines/evaluation.py` | `test_evaluation_and_calibration`, `test_youden_threshold_precision_no_rounding_drop`, `test_pixel_metrics_and_threshold_sweep` | VERIFIED |
| AEGIS-REQ-13 | Real permitted industrial dataset benchmark (VisA/MVTec AD) | Mandatory | 3+ | `api/routes.py` (`/benchmarks/run-dataset`), `data/datasets/` | Pipeline verified on synthetic dataset; `data/datasets/` currently empty awaiting permitted real subset | PARTIALLY VERIFIED |
| AEGIS-REQ-14 | Logical / structural anomaly analysis (missing/extra parts) | Research | 5 | Not yet implemented | None (explicitly separated from texture models) | NOT STARTED |
| AEGIS-REQ-15 | Open-world / zero-shot unknown anomaly discovery | Research | 5 | Not yet implemented | None | NOT STARTED |
| AEGIS-REQ-16 | Reliability states, abstention, human review notes | Mandatory | 2b | `services/inspection.py`, `App.tsx` | `test_model_lifecycle_integrity_and_review`, live E2E review save | VERIFIED |
| AEGIS-REQ-17 | Validation-only threshold selection & promotion (non-probability) | Mandatory | 3b | `api/routes.py`, `BenchmarksTab.tsx` | `test_real_dataset_benchmark_and_manifest` | VERIFIED |
| AEGIS-REQ-18 | Model lifecycle (draft, fit, activate, deactivate, SHA-256 verify) | Mandatory | 4 | `services/models.py`, `api/routes.py` | `test_model_lifecycle_integrity_and_review`, `test_model_verify_and_inspection_exports` | VERIFIED |
| AEGIS-REQ-19 | Bounded sequential batch runner, cancellation, recovery, JSON/CSV | Mandatory | 2b | `services/batch.py`, `BatchTab.tsx` | `test_batch_partial_failure_export_and_recovery`, `06_batch.png` | VERIFIED |
| AEGIS-REQ-20 | Inspection exports (JSON report, Regions CSV, Evidence ZIP bundle) | Mandatory | 4 | `api/routes.py`, `App.tsx` | `test_model_verify_and_inspection_exports` | VERIFIED |
| AEGIS-REQ-21 | 7-tab React/TS/Vite UI with zoom, compare, region highlight | Mandatory | 3 | `frontend/src/*` | `tsc -b && vite build`, `scripts/verify_e2e.py` (7/7 screenshots) | VERIFIED |
| AEGIS-REQ-22 | Security (path confinement, filename sanitization, tamper block, localhost) | Mandatory | 2b | `core/paths.py`, `services/models.py`, `scripts/restore.ps1` | `test_path_confinement_blocks_traversal`, `test_sanitize_filename`, `test_model_verify_and_inspection_exports` | VERIFIED |
| AEGIS-REQ-23 | Unified automation (`verify_all.ps1`) & clean-install test | Mandatory | 4 | `scripts/verify_all.ps1`, `scripts/env.ps1`, `scripts/start_dev.ps1` | `verify_all.ps1` passes; fresh clean-room install drill not yet executed | IMPLEMENTED UNVERIFIED |
| AEGIS-REQ-24 | Non-destructive backup & SHA-256 verified restore scripts | Mandatory | 4 | `scripts/backup.ps1`, `scripts/restore.ps1` | Non-destructive drill verified (`aegis_data_20261220_120617_drill.zip`, SHA-256 verified, restored `db/aegis.db` to `.cache/restore_staging`) | VERIFIED |
