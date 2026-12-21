# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, Phase 14 research complete — standalone tiling rejected on `val`, Phase 13 `0e05bf5` preserved as baseline; **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_13_LOCALISATION_REPORT.md`, and `docs/research/PHASE_14_TILING_RESEARCH_REPORT.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"`.
4. Preserve all existing commits, benchmark reports, and `data/datasets/VisA_20220922.tar` (CC BY 4.0). Do not push to GitHub. Do not implement video/VIGIL.

## Next Recommended Action (Phase 15 Candidate)
Evaluate a **hybrid two-stage** pipeline on `val` first: Phase 13 full-image detector (`Image AUROC 0.9978`, `FPR 0.0000`) for image-level gating + overlap-aware tiling (`tile_size=512`, `overlap=0.25`) strictly for localisation on images flagged as anomalous.
