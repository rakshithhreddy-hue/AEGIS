# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, Phase 16 complete and verified locally — Phase 13 `0e05bf5` preserved as production baseline; **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_13_LOCALISATION_REPORT.md`, and `docs/research/PHASE_16_ALIGNMENT_RESEARCH_REPORT.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"`.
4. Preserve all existing commits, benchmark reports, and `data/datasets/VisA_20220922.tar` (CC BY 4.0). Do not push to GitHub. Do not implement video/VIGIL.

## Next Recommended Action (Phase 17)
Validate experimental modules on VisA PCB1 (`val`-first, zero test tuning):
- `AEGIS-REQ-14`: `backend/src/aegis/engines/structural.py` (component-layout anomaly validation & calibration)
- `AEGIS-REQ-15`: `backend/src/aegis/engines/novelty.py` (lightweight open-world novelty & model disagreement)
- Or verify `resnet18_v1` (`AEGIS-REQ-07`, `DEF-010`) only if free RAM exceeds `2.0 GB`.
