# AEGIS — Phase History

| Phase | Commit | Summary | Verified Results |
|---|---|---|---|
| Phase 0 — Initial Platform | `39e310e` | Initial full-stack static-image anomaly detection platform (FastAPI, SQLite, 6 AI/CV engines, React 19/TS/Vite) | Baseline build & tests |
| Phase 1 — Governance & Evaluation | `0487837` | Restored governance docs, added evaluation/calibration and dataset manifest engines | Ruff 0, Pytest passed |
| Phase 2 — Dataset/Benchmark APIs | `58bf108` | Dataset & benchmark persistence, APIs, traversal confinement | Ruff 0, Pytest 10/10, build passed |
| Phase 2b — Interrupted Recovery | `162763e` | Recovered model lifecycle, SHA-256 integrity, reliability states, human review, bounded batch runner, 7-tab UI; fixed untrained-model abstention bypass | Ruff 0, Pytest 13/13, build passed |
| Phase 3 — Live E2E & Neural CPU | `300e704` | Live 7-tab Microsoft Edge Playwright E2E, `mobilenet_v3_small_v1` CPU inference (2.89× separation, 19.6ms warm, +272.6 MB RSS), spatial zoom/compare/region highlight, model deactivate, fixed 4 defects | Ruff 0, Pytest 15/15, build passed |
| Phase 3b — Val Threshold Promotion | `04472f2` | Validation-only benchmark threshold promotion (`POST /api/v1/benchmarks/{id}/apply-threshold`, rejecting `test` splits) | Ruff 0, Pytest 15/15, build passed |
| Phase 4 — Pixel Metrics, Tiling, Exports & Ops | `30de47a` | Pixel-level AUROC/IoU/Dice, threshold stability sweep, Hann-weighted overlap tiling, model integrity `/verify` endpoint, inspection CSV & ZIP evidence bundle exports, `verify_all.ps1`, `backup.ps1`, `restore.ps1`, full 24-requirement inventory | `verify_all.ps1` EXIT 0: Ruff 0, Pytest 18/18, build passed, backup/restore drill passed |
| Phase 4b — Doctor, Benchmark CLI & Continuation | `2b7e95d` | `MASTER_CONTINUATION_PROMPT.md`, `scripts/doctor.ps1`, `scripts/run_benchmark.py`, pixel-mask CLI test | `doctor.ps1` 10/10 EXIT 0; `verify_all.ps1` EXIT 0: Ruff 0, Pytest 19/19, build 1.06s |
| Phase 5 — Research, AU-PRO/Pixel-AP, CSV & Structural | `8f19f79` | `PHASE_5_RESEARCH.md`, `compute_pro_auc`, `pixel_ap`, `--csv` export, experimental `structural.py`, `test_phase5.py`, `INTERRUPTION_HANDOVER.md` (fixed integration boundary & FPR tie handling) | `doctor.ps1` 10/10 EXIT 0; `verify_all.ps1` EXIT 0: Ruff 0, Pytest 22/22, build 1.93s |
| Phase 5b — AU-PRO, Structural & Tiling Hardening | `90de1d1` | Hardened `compute_pro_auc()` validation & origin, `StructuralLayoutChecker` `fg_mode` & input validation, edge-case regression tests | `verify_all.ps1` EXIT 0: Ruff 0, Pytest 24/24, build 995ms |
| Phase 6–8 — Dataset Research, Structural Viz & Novelty | (committed after verify_all) | `PHASE_6_DATASET_RESEARCH.md`, `DATASET_LICENSING_MATRIX.md`, `DATASET_SELECTION_RECOMMENDATION.md`, `annotate_structural_evidence()`, `novelty.py`, `process_rss_mb`, `test_phase6_plus.py` | `verify_all.ps1` EXIT 0: Ruff 0, Pytest 27/27, build 1.30s |
