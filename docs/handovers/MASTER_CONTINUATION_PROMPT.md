# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, last verified engineering commit `5d1ffa0`, **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/FINAL_CONTEXT_HANDOVER.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_10B_OPTIMISATION_REPORT.md`, and `docs/project/REQUIREMENT_TRACEABILITY.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"` and print an incoming handshake with actual RAM, disk, and Git state.
4. Preserve all existing commits, benchmark reports, and `data/datasets/VisA_20220922.tar` (CC BY 4.0). Do not push to GitHub. Do not implement video/VIGIL.

## Exact Next Milestone — Phase 12
Wire `select_pixel_validation_threshold()` (Phase 11, `backend/src/aegis/engines/evaluation.py`) into `scripts/run_benchmark.py` via `--calibrate-pixel`:
- Calibrate strictly on `val` masks (never `test`).
- Evaluate on untouched held-out `test` of `data/datasets/visa_pcb1/`.
- Compare IoU, Dice, Pixel AP, Pixel AUROC, and AU-PRO against Phase 10B (`0.0238 / 0.0392 / 0.1280 / 0.9150 / 0.6876`).
- Preserve image-level detection performance (`0.9978`–`1.0000` AUROC).
- Add regression tests, run `scripts/verify_all.ps1`, update handovers, and commit locally.
