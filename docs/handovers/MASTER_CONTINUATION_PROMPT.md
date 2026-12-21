# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, Phase 12 complete and verified locally, **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/FINAL_CONTEXT_HANDOVER.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_12_PIXEL_CALIBRATION_REPORT.md`, and `docs/project/REQUIREMENT_TRACEABILITY.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"` and print an incoming handshake with actual RAM, disk, and Git state.
4. Preserve all existing commits, benchmark reports, and `data/datasets/VisA_20220922.tar` (CC BY 4.0). Do not push to GitHub. Do not implement video/VIGIL.

## Phase 12 Status (COMPLETE)
- Wired `select_pixel_validation_threshold()` into `scripts/run_benchmark.py` via `--calibrate-pixel` / `--pixel-candidates` (strictly `val`-only).
- Added `backend/tests/test_phase12.py`.
- Verified VisA PCB1 held-out `test` (`512px/g32/b4096/recall_at_min`): Image AUROC **`0.9978`** preserved, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, IoU **`0.0238 → 0.0279` (+17.2%)**, Dice **`0.0392 → 0.0474` (+20.9%)**.
- `scripts/verify_all.ps1`: **EXIT 0** (Ruff 0, Pytest `36 passed, 1 warning`, build `1.24s`).
