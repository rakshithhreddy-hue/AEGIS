# AEGIS — Final Context Handover

**Project Root (ONLY authorised location)**: `F:\ENGINEERING PROJECTS\AEGIS`  
**Date**: `2026-12-21T10:12+05:30`  
**Git Branch**: `master`  
**Verified Engineering HEAD**: `5d1ffa0` (`feat(aegis): Phase 11 decoupled validation-only pixel threshold calibration and tests`)  
**Remote State**: Ahead of `origin/master` by `13` local commits (**NOT pushed**; no push authorised).  
**Working Tree (before this handover commit)**: Clean (`nothing to commit, working tree clean`).

---

## 1. Original Project Identity & Scope
- **Title**: **AEGIS — Spatial Intelligence**
- **Purpose**: Local-first, software-only, **image-only** industrial static-image visual anomaly detection, spatial defect localisation, reliability evaluation, and evidence-backed inspection platform.
- **Explicitly Excluded**: Video processing, VIGIL, physical hardware integration, cloud microservices (Kubernetes/Kafka/Redis), unverified confidence percentages.
- **Storage Rule**: Every AEGIS-owned file (code, venv, `.cache/`, `.cache/torch/`, `data/datasets/`, `data/db/`, `data/reports/`, logs, temp files, E2E artifacts) stays strictly inside `F:\ENGINEERING PROJECTS\AEGIS`.
- **Architecture**: Modular monolith — FastAPI (`backend/src/aegis/`), SQLite (WAL + safe additive column migrations), React 19 + TypeScript + Vite (`frontend/src/`). Tab components (`BatchTab.tsx`, `DatasetsTab.tsx`, `BenchmarksTab.tsx`) live directly under `frontend/src/`.

## 2. Complete Phase & Commit History
| Phase | Commit | Summary | Verified Evidence |
|---|---|---|---|
| Phase 0 | `39e310e` | Initial full-stack static-image anomaly detection platform | Baseline build & tests |
| Phase 1 | `0487837` | Governance docs, evaluation/calibration & dataset manifest engines | Ruff 0, Pytest passed |
| Phase 2 | `58bf108` | Dataset & benchmark persistence, APIs, traversal confinement | Ruff 0, Pytest 10/10 |
| Phase 2b | `162763e` | Model lifecycle, SHA-256 integrity, reliability states, human review, batch runner, 7-tab UI | Ruff 0, Pytest 13/13 |
| Phase 3 | `300e704` | Live 7-tab Playwright E2E (Edge), MobileNetV3-Small CPU inference, zoom/compare/region highlight, deactivate | Ruff 0, Pytest 15/15 |
| Phase 3b | `04472f2` | Validation-only threshold promotion (`/apply-threshold`, rejects `test` split) | Ruff 0, Pytest 15/15 |
| Phase 4 | `30de47a` | Pixel AUROC/IoU/Dice, sweep, Hann tiling, model `/verify`, CSV/ZIP exports, `verify_all.ps1`, `backup.ps1`, `restore.ps1` | Pytest 18/18, backup/restore drill |
| Phase 4b | `2b7e95d` | `MASTER_CONTINUATION_PROMPT.md`, `doctor.ps1`, `run_benchmark.py` | `doctor.ps1` 10/10, Pytest 19/19 |
| Phase 5 | `8f19f79` | `PHASE_5_RESEARCH.md`, `compute_pro_auc`, `pixel_ap`, `--csv`, experimental `structural.py`, `INTERRUPTION_HANDOVER.md` | `doctor.ps1` 10/10, Pytest 22/22 |
| Phase 5b | `90de1d1` | Hardened `compute_pro_auc()` & `StructuralLayoutChecker` validation + edge-case tests | Pytest 24/24, build 995ms |
| Phase 6–8 | `a1e4756` | Dataset licensing docs, `annotate_structural_evidence()`, `novelty.py`, `process_rss_mb`, clean-room tests | Pytest 27/27, build 1.30s |
| Phase 9 | `73427cf` | Verified & extracted VisA PCB1 (**CC BY 4.0**), `prepare_visa_pcb1.py`, real benchmarks, `VISA_PCB1_BENCHMARK_REPORT.md` | Pytest 29/29, build 925ms |
| Phase 10 | `2f21116` | `recall_at_min` / `precision_at_min` / `max_fnr` calibration, `512px/g32` PCB1 benchmarks | Pytest 32/32, build 1.64s |
| Phase 10B | `93cd674` | `--max-memory-patches`, `bank=4096` scaling on `512px/g32`, `PHASE_10B_OPTIMISATION_REPORT.md` | Pytest 33/33, build 1.93s |
| Phase 11 | `5d1ffa0` | `select_pixel_validation_threshold()` in `evaluation.py`, `test_phase11.py` | `verify_all.ps1` EXIT 0: Pytest 35/35, build 1.82s |

## 3. Preserved Real VisA PCB1 Benchmark Results (Historical Measured)
- **Dataset**: `data/datasets/VisA_20220922.tar` (`1,929,840,640 bytes`, SHA-256 `2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362`), **CC BY 4.0** (`LICENSE-DATASET` verified inside archive).
- **Extracted**: `data/datasets/visa_pcb1_raw/` (`1,207` files); adapted leak-free `data/datasets/visa_pcb1/` (`40` train normal, `20+20` val, `30+30` test, `50` pixel masks, `0` missing/corrupt/duplicates/leakage).
- **Held-out `test` (`n=60`, `30` pixel masks), `mobilenet_v3_small_v1` + `patchcore_lite`**:
  - `256px / g16 / bank=2048 / recall_at_min(0.95)`: Image AUROC **`1.0000`**, AP **`1.0000`**, P `1.0000`, R `0.6667`, F1 `0.8000`, FPR `0.0000`, Pixel AUROC `0.8792`, Pixel AP `0.1241`, AU-PRO `0.5839`, IoU `0.0167`, Dice `0.0281`, latency `26.96 ms`, RSS `404.0 MB`.
  - `512px / g32 / bank=4096 / recall_at_min(0.95)`: Image AUROC **`0.9978`**, AP **`0.9978`**, P `1.0000`, R `0.6667`, F1 `0.8000`, FPR `0.0000`, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, IoU `0.0238`, Dice `0.0392`, latency `108.42 ms`, RSS `419.6 MB`.
- **Report inventory in `data/reports/`**: `visa_pcb1_texture_patchcore.{json,csv}`, `visa_pcb1_mobilenet_patchcore.{json,csv}`, `visa_pcb1_experimental.json`, `phase10_pcb1_mnv3_512_g32_{youden,recall}_20261221_093052.{json,csv}`, `phase10b_pcb1_mnv3_{256_g16_recall_b2048,512_g32_recall_b4096}_20261221_094840.{json,csv}`.

## 4. Hardware & Environment Constraints
- **RAM**: `7.83 GB` total (**`0.73 GB` free** at handover check — run CPU workloads sequentially only!).
- **Disk (`F:`)**: `178.79 GB` free.
- **Python / PyTorch**: `Python 3.12.2`, `torch 2.16.0+cpu`, `torchvision 0.29.2+cpu`, `cuda=False`.
- **Cached weights**: `mobilenet_v3_small-047dcff4.pth` (`9.83 MB`).
- **Deferred**: `resnet18_v1` weights (`DEF-010`) — do not download unless free RAM > `2.0 GB`.

## 5. Requirement & Defect Summary
- **Requirement Inventory**: **21 / 24 (87.5%) VERIFIED**, `1` `PARTIALLY VERIFIED` (`AEGIS-REQ-07` ResNet18 deferred), `2` `EXPERIMENTAL` (`AEGIS-REQ-14` `structural.py`, `AEGIS-REQ-15` `novelty.py`).
- **Open Defects**: `DEF-010` (`resnet18_v1` deferred at `<2 GB` free RAM), `DEF-012` (non-blocking Starlette `httpx` deprecation warning). **0 critical/high open defects.**

## 6. Exact Next Milestone (DO NOT START IN THIS HANDOVER)
**PHASE 12 — Decoupled Pixel Threshold Calibration & Localisation Optimisation**:
1. Inspect `select_pixel_validation_threshold()` in `backend/src/aegis/engines/evaluation.py`.
2. Wire it into `scripts/run_benchmark.py` via `--calibrate-pixel` (calibrating strictly on `val` masks, never `test`).
3. Evaluate on untouched held-out `test` split of `data/datasets/visa_pcb1/`.
4. Compare IoU, Dice, Pixel AP, Pixel AUROC, and AU-PRO against the Phase 10B baseline (`0.0238 / 0.0392 / 0.1280 / 0.9150 / 0.6876`).
5. Preserve image-level detection performance.
6. Add regression tests for edge cases and data leakage.
7. Run `scripts/verify_all.ps1`, update docs, and commit locally (never push).

## 7. Files to Read First & Verification Commands
Read first: `AGENTS.md`, `docs/handovers/FINAL_CONTEXT_HANDOVER.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_10B_OPTIMISATION_REPORT.md`, `docs/project/REQUIREMENT_TRACEABILITY.md`, `docs/quality/DEFECT_REGISTER.md`.
```powershell
& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"
& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"
```
