# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, Phase 15 hybrid research complete — Phase 13 `0e05bf5` preserved as production baseline; **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_13_LOCALISATION_REPORT.md`, and `docs/research/PHASE_15_HYBRID_RESEARCH_REPORT.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"`.
4. Preserve all existing commits, benchmark reports, and `data/datasets/VisA_20220922.tar` (CC BY 4.0). Do not push to GitHub. Do not implement video/VIGIL.

## Next Recommended Action (Phase 16)
Implement **per-stage pixel threshold calibration / z-score alignment** (strictly on `val`) for the hybrid two-stage pipeline to eliminate the Stage 1 (`normal_mean=9.4289`) vs Stage 2 (`normal_mean=9.2281`) score-scale mismatch that caused held-out `test` IoU/Dice regression while AU-PRO rose `0.6903 → 0.7306`.
