# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-20T13:21+05:30`
**Project Root (ONLY authorised location)**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` (local commits only — **NOT pushed** to GitHub)

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `CURRENT_PHASE.md`, `PHASE_HISTORY.md`, `REQUIREMENT_TRACEABILITY.md`, and `DEFECT_REGISTER.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"`.
4. Never reset/discard/stash changes or push to GitHub without explicit user approval.

## Verified State
- `scripts/verify_all.ps1`: **EXIT 0** — Ruff 0, Pytest **27 passed, 0 failed, 0 skipped, 1 warning** (18.67s), Frontend build **1.30s**.
- `mobilenet_v3_small-047dcff4.pth` (`9.83 MB`) cached & verified on CPU. `resnet18_v1` deferred (`0.99 GB` free RAM).
- Dataset licensing research complete (`PHASE_6_DATASET_RESEARCH.md`, `DATASET_LICENSING_MATRIX.md`, `DATASET_SELECTION_RECOMMENDATION.md`).
- Experimental modules ready and unit-tested: `engines/structural.py` (layout + visual annotation) and `engines/novelty.py` (lightweight OOD + model disagreement).
- `scripts/run_benchmark.py` supports image+pixel metrics (AUROC, AP, AU-PRO, IoU, Dice), `--output`, `--csv`, and `process_rss_mb`.

## Remaining Gated Items
1. User decision on permitted real industrial dataset subset placed inside `data/datasets/` (VisA `pcb1` or MVTec AD category).
2. Verify `resnet18_v1` only when free RAM > `2.0 GB`.
3. Evaluate experimental `structural.py` and `novelty.py` on real industrial categories (e.g., MVTec LOCO AD) once licensed.
