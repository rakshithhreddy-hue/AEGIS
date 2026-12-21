# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, Phase 19 complete and verified locally — Phase 13 `0e05bf5` preserved as production baseline; **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, and `docs/research/PHASE_19_E2E_AND_RELEASE_AUDIT.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"`.
4. Preserve all existing commits, benchmark reports, `data/datasets/VisA_20220922.tar` (CC BY 4.0), and the two untracked user-requested PDF files (`docs/handovers/AEGIS_HANDOVER_SUMMARY.pdf`, `scripts/generate_handover_pdf.py`). Do not push to GitHub. Do not implement video/VIGIL.

## Next Recommended Action (Phase 20)
1. Fix `DEF-017` so `GET /api/v1/models/extractors` checks cached weight files without importing `torch`/`torchvision`, eliminating the `12.9s` cold-start UI delay.
2. Verify `resnet18_v1` (`AEGIS-REQ-07`, `DEF-010`) only if free RAM exceeds `2.0 GB`.
