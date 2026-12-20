# AEGIS — Continuation Starter Prompt

Resume **AEGIS — Spatial Intelligence** at `F:\ENGINEERING PROJECTS\AEGIS`.

1. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/handovers/CURRENT_PHASE.md`, `docs/handovers/PHASE_HISTORY.md`, and `docs/project/REQUIREMENT_TRACEABILITY.md`.
2. Run `git status` and `git log -n 5 --oneline`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"` to verify Ruff, Pytest, and Frontend production build.
4. Current verified baseline: Phase 4 complete (**19/24 = 79.2%** of expanded industrial inventory verified; historical `11/13 = 84.6%` preserved), MobileNetV3-Small CPU verified, pixel-level metrics & Hann tiling ready, evidence ZIP/CSV exports ready, model `/verify` endpoint ready, backup/restore drill verified.
5. Next unblocked tasks:
   - Benchmark on a permitted real industrial dataset subset placed in `data/datasets/` (VisA or MVTec AD).
   - Verify `resnet18_v1` when free RAM > 2 GB.
   - Run a clean-room fresh install drill.

Constraints: image-only, strictly inside `F:\ENGINEERING PROJECTS\AEGIS`, do not push to GitHub without explicit approval, never fabricate metrics/datasets/confidence scores.
