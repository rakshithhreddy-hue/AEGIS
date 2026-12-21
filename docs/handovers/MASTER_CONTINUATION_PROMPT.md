# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, Phase 17 complete and verified locally — Phase 13 `0e05bf5` preserved as production baseline; **NOT pushed** to GitHub).

## Mandatory Incoming Handshake
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_16_ALIGNMENT_RESEARCH_REPORT.md`, and `docs/research/PHASE_17_EXPERIMENTAL_VALIDATION_REPORT.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"`.
4. Preserve all existing commits, benchmark reports, and `data/datasets/VisA_20220922.tar` (CC BY 4.0). Do not push to GitHub. Do not implement video/VIGIL.

## Next Recommended Action (Phase 18)
1. Optionally surface validation-calibrated `LightweightNoveltyDetector` (`1.2279` on PCB1 `val`; held-out `test` AUROC `0.9511`, F1 `0.9375`, R `1.0000`, `34.68 ms`) as a complementary OOD/disagreement warning alongside Phase 13 PatchCore-Lite (without replacing Phase 13).
2. Verify `resnet18_v1` (`AEGIS-REQ-07`, `DEF-010`) only if free RAM exceeds `2.0 GB`.
