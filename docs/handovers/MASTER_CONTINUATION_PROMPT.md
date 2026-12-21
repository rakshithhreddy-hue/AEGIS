# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, Phase 18 complete and verified locally — Phase 13 `0e05bf5` preserved as production baseline; **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, and `docs/research/PHASE_18_NOVELTY_WARNING_INTEGRATION_REPORT.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"`.
4. Preserve all existing commits, benchmark reports, `data/datasets/VisA_20220922.tar` (CC BY 4.0), and the two untracked user-requested PDF files (`docs/handovers/AEGIS_HANDOVER_SUMMARY.pdf`, `scripts/generate_handover_pdf.py`). Do not push to GitHub. Do not implement video/VIGIL.

## Next Recommended Action (Phase 19)
1. Run a live Playwright E2E check covering the Phase 18 novelty badge UI states (`unavailable` / `normal_range` / `warning` / `error`) and complete a clean-installation / release-readiness audit.
2. Verify `resnet18_v1` (`AEGIS-REQ-07`, `DEF-010`) only if free RAM exceeds `2.0 GB`.
