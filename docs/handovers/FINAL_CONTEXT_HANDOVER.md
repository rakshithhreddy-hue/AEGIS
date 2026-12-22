# AEGIS — Final Context Handover

**Project Root (ONLY authorised location)**: `F:\ENGINEERING PROJECTS\AEGIS`  
**Date**: `2026-12-21T20:38+05:30`  
**Git Branch**: `master`  
**Verified Engineering HEAD**: `d439086` (`test(aegis): Phase 19 live Playwright E2E for novelty UI states and release-readiness audit`)  
**Remote State**: `origin` points to `https://github.com/rakshithhreddy/aegis-spatial-intelligence.git` — ahead by `22` local commits (**NOT pushed**).  
**Working Tree**: Clean of tracked modifications (two untracked user-requested PDF files preserved: `docs/handovers/AEGIS_HANDOVER_SUMMARY.pdf`, `scripts/generate_handover_pdf.py`).

---

## 1. Original Project Identity & Scope
- **Title**: **AEGIS — Spatial Intelligence**
- **Purpose**: Local-first, software-only, **image-only** industrial static-image visual anomaly detection, spatial defect localisation, reliability evaluation, and evidence-backed inspection platform.
- **Explicitly Excluded**: Video processing, VIGIL, physical hardware integration, cloud microservices (Kubernetes/Kafka/Redis), unverified confidence percentages.
- **Storage Rule**: Every AEGIS-owned file (code, venv, `.cache/`, `.cache/torch/`, `data/datasets/`, `data/db/`, `data/reports/`, logs, temp files, E2E artifacts) stays strictly inside `F:\ENGINEERING PROJECTS\AEGIS`.
- **Architecture**: Modular monolith — FastAPI (`backend/src/aegis/`), SQLite (WAL + safe additive column migrations), React 19 + TypeScript + Vite (`frontend/src/`). Tab components (`BatchTab.tsx`, `DatasetsTab.tsx`, `BenchmarksTab.tsx`) live directly under `frontend/src/`.

## 2. Complete Phase & Commit History (Phases 0 – 19)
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
| Phase 11 | `5d1ffa0` | `select_pixel_validation_threshold()` in `evaluation.py`, `test_phase11.py` | Pytest 35/35, build 1.82s |
| Phase 12 | `2730672` | Wired `--calibrate-pixel` into `run_benchmark.py`, `test_phase12.py`, `PHASE_12_PIXEL_CALIBRATION_REPORT.md` | IoU `0.0238→0.0279`, Dice `0.0392→0.0474`, Pytest 36/36 |
| Phase 13 | `0e05bf5` | Root-cause diagnostics, `--pixel-smooth-sigma 8.0`, `test_phase13.py` (**Production Baseline**) | Pixel AP `0.1328`, AU-PRO `0.6903`, Pytest 37/37 |
| Phase 14 | `05f50e3` | `val`-only overlap tiling (`512t/0.25o`) — **Rejected** (`test` untouched) | Image AUROC `0.8275`, FPR `0.55` on `val` |
| Phase 15 | `2c6ce2d` | Hybrid two-stage (`S1` gating + conditional `S2` tiling) — **Not Promoted** | AU-PRO `0.7306`, AP `0.0935`, IoU `0.0095` |
| Phase 16 | `8026707` | Hybrid score alignment (`zscore_blend_50`) — **Not Promoted** | Pixel AUROC `0.9194`, AU-PRO `0.7244`, AP `0.1184`, Pytest 40/40 |
| Phase 17 | `e9b9546` | Validated `structural.py` (`FPR 0.50`) & `novelty.py` (`val`-cal `1.2279` → `test` F1 `0.9375`, R `1.0000`) | Pytest 42/42, logged `DEF-015`, `DEF-016` |
| Phase 18 | `0342a5d` | Compatibility-scoped `NoveltyCalibrationRecord`, DB/API/export/UI integration | Pytest 45/45, build `1.18s` |
| Phase 19 | `d439086` | Live Playwright E2E for 4/4 novelty UI states + release-readiness audit | E2E `EXIT 0`, logged `DEF-017`, `verify_all.ps1` `EXIT 0` |

## 3. Preserved Real VisA PCB1 Benchmark Results (Historical Measured)
- **Dataset**: `data/datasets/VisA_20220922.tar` (`1,929,840,640 bytes`, SHA-256 `2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362`), **CC BY 4.0**.
- **Adapted leak-free `data/datasets/visa_pcb1/`**: `40` train normal, `20+20` val, `30+30` test, `50` pixel masks, `0` missing/corrupt/duplicates/leakage.
- **Production Baseline (Phase 13 `0e05bf5`, held-out `test`, `n=60`, `30` masks)**:
  - `512px / g32 / bank=4096 / recall_at_min(0.95) / --calibrate-pixel / --pixel-smooth-sigma 8.0`:
  - Image AUROC **`0.9978`**, AP **`0.9978`**, P `1.0000`, R `0.6667`, F1 `0.8000`, FPR **`0.0000`**, Pixel AUROC **`0.9160`**, Pixel AP **`0.1328`**, AU-PRO **`0.6903`**, IoU **`0.0279`**, Dice **`0.0475`**, latency `105.57 ms`, RSS `420.8 MB`.

## 4. Hardware & Environment Constraints
- **RAM**: `7.83 GB` total (`1.39 GB` free at Phase 19 `doctor.ps1` check — run CPU workloads sequentially only!).
- **Disk (`F:`)**: `178.78 GB` free.
- **Python / PyTorch**: `Python 3.12.2`, `torch 2.16.0+cpu`, `torchvision 0.29.2+cpu`, `cuda=False`.
- **Cached weights**: `mobilenet_v3_small-047dcff4.pth` (`9.83 MB`).
- **Deferred**: `resnet18_v1` weights (`DEF-010`) — do not download unless free RAM > `2.0 GB`.

## 5. Requirement & Defect Summary
- **Requirement Inventory**: **21 / 24 (87.5%) VERIFIED**, `1` `PARTIALLY VERIFIED` (`AEGIS-REQ-07` ResNet18 deferred), `2` `EXPERIMENTAL` (`AEGIS-REQ-14` `structural.py`, `AEGIS-REQ-15` `novelty.py`).
- **Open Defects**: `DEF-010` (`resnet18_v1` deferred at `<2 GB` free RAM), `DEF-012` (non-blocking Starlette `httpx` deprecation warning), `DEF-015` (hardcoded novelty threshold `2.0` must be `val`-calibrated), `DEF-016` (Otsu `50%` FPR on textured PCBs), `DEF-017` (cold `12.9s` `torch` import on `GET /api/v1/models/extractors`). **0 critical/high open defects.**

## 6. Exact Next Milestone (Phase 20)
1. Fix **`DEF-017`** so `GET /api/v1/models/extractors` probes cached weight files on disk without importing `torch`/`torchvision`, eliminating the `12.9s` cold-start UI delay.
2. Verify `resnet18_v1` (`AEGIS-REQ-07`, `DEF-010`) only when free RAM exceeds `2.0 GB`.
