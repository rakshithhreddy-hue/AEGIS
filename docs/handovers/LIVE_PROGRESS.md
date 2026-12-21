# AEGIS — Live Progress Tracker

- **Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
- **Last Checkpoint**: `2026-12-21T10:47+05:30`
- **Current Phase**: Phase 14 — Overlap-Aware Tiling Investigation Complete (Rejected on `val` Gate; Phase 13 Baseline Preserved)
- **Full Industrial Requirement Inventory**: **21 / 24 (87.5%) verified**, **2 EXPERIMENTAL** (`AEGIS-REQ-14`, `AEGIS-REQ-15`), **1 PARTIALLY VERIFIED** (`AEGIS-REQ-07` ResNet18 deferred on `<2 GB` RAM hosts)
- **Critical / High Open Defects**: `0`

## Verified Results
- **Phase 10B (`93cd674`)**: `doctor.ps1` **10/10 PASS**, `verify_all.ps1` **EXIT 0** (33/33 passed, build `1.93s`).
  - `512px / g32 / recall_at_min / bank=4096`: Image AUROC **`0.9978`**, AP **`0.9978`**, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, latency `108.42 ms`, RSS `419.6 MB`.
- **Phase 11 (`5d1ffa0`)**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **35 passed, 0 failed, 0 skipped, 1 warning** (196.08s), Frontend `tsc -b && vite build` passed in **1.82s**.
  - Added `select_pixel_validation_threshold()` in `backend/src/aegis/engines/evaluation.py` (validation-only max Dice/IoU pixel threshold decoupled from image-level threshold).
  - Added `backend/tests/test_phase11.py`.
- **Phase 12 (`2730672`)**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **36 passed, 1 warning** (`59.48s`), Frontend `tsc -b && vite build` **`1.24s`**.
  - Wired `select_pixel_validation_threshold()` into `scripts/run_benchmark.py` via `--calibrate-pixel` / `--pixel-candidates` (strictly `val`-only, never tunes on `test`).
  - Added `backend/tests/test_phase12.py`.
  - VisA PCB1 held-out `test` (`512px / g32 / bank=4096 / recall_at_min`): Image AUROC **`0.9978`**, AP **`0.9978`**, P/R/F1 `1.0000 / 0.6667 / 0.8000`, FPR `0.0000`, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, IoU **`0.0238 → 0.0279` (+17.2%)**, Dice **`0.0392 → 0.0474` (+20.9%)**, pixel thr `10.8413` vs image thr `11.0829`.
- **Phase 13 (`0e05bf5`)**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **37 passed, 1 warning** (`47.71s`), Frontend `tsc -b && vite build` **`2.96s`**.
  - Diagnosed `val`-only root cause of low Pixel AP (`0.2129%` mean defect area, `bg_p99=10.1081 > mean_gt=9.4708`, tiny `<0.2%` AP `0.0309` vs small `0.2–1.0%` AP `0.1200`).
  - Added optional `--pixel-smooth-sigma` to `scripts/run_benchmark.py` and `backend/tests/test_phase13.py`.
  - VisA PCB1 held-out `test` (`val`-selected `sigma=8.0`): Image AUROC **`0.9978`** preserved, Pixel AUROC **`0.9160`**, Pixel AP **`0.1280 → 0.1328` (+3.75%)**, AU-PRO **`0.6876 → 0.6903`**, IoU **`0.0279`**, Dice **`0.0475`**, RSS `420.8 MB`.
- **Phase 14 (negative/trade-off result, `val`-only)**:
  - Tested overlap-aware tiling (`tile_size=512`, `overlap=0.25`, `256px/g16/b4096`) strictly on `val` (`data/reports/phase14_tiling_val_experiment.json`); **did NOT touch `test`**.
  - Localisation improved (`Pixel AP 0.0764→0.0947`, `AU-PRO 0.8175→0.8415`, `IoU 0.0583→0.0692`, `Dice 0.1027→0.1223`), but image-level detection regressed severely (`AUROC 0.9650→0.8275`, `FPR 0.05→0.55`), with `4.04×` latency (`427 ms`) and `+108.5 MB` RSS (`529.3 MB`).
  - **Rejected** as standalone replacement; Phase 13 (`0e05bf5`) remains the baseline.

## Next Recommended Tasks
1. Evaluate a **hybrid two-stage** pipeline (full-image Phase 13 for image gating + tiled map strictly for localisation on anomalous images).
2. Verify `resnet18_v1` only when free RAM exceeds `2.0 GB`.
