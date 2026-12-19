# AEGIS — Continuation Starter Prompt

Resume development of **AEGIS — Spatial Intelligence** at:
`F:\ENGINEERING PROJECTS\AEGIS`

Before making changes:
1. Read `docs/handovers/LIVE_PROGRESS.md`.
2. Run `git status` and verify the repository matches the tracker.
3. Dot-source `scripts/env.ps1` in PowerShell so all pip/torch/hf/npm/tmp caches stay inside `F:\ENGINEERING PROJECTS\AEGIS\.cache`.
4. Current verified baseline: FastAPI backend + 6 AI/CV engines (`padim_lite`, `patchcore_lite`) + SQLite + React 19/TypeScript/Vite frontend. `pytest` passes 7/7 and `npm run build` succeeds.
5. Continue from the "Exact Next Action" recorded in `LIVE_PROGRESS.md` (e.g., pluggable PyTorch CNN extractor, validation threshold calibration, Playwright E2E tests, or evaluating on real datasets).

Constraints:
- Static images only (no video / VIGIL).
- All project files, venvs, caches, databases, models, logs, and uploads must remain inside `F:\ENGINEERING PROJECTS\AEGIS`.
- Hardware: i7-10750H, ~7.83 GB RAM, GTX 1650 Max-Q 4 GB VRAM — preserve CPU fallback, lazy loading, bounded concurrency, and memory-aware processing.
- Never fabricate anomaly scores, benchmarks, or citations.
