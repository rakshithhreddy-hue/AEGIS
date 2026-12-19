# AEGIS — Continuation Starter Prompt

Resume development of **AEGIS — Spatial Intelligence** at:
`F:\ENGINEERING PROJECTS\AEGIS`

Before making changes:
1. Read `docs/handovers/LIVE_PROGRESS.md`, `docs/handovers/CURRENT_PHASE.md`, `docs/handovers/AGENT_HANDOVER.md`, and `docs/quality/DEFECT_REGISTER.md`.
2. Run `git status` and `git log -n 5 --oneline` to verify the repository matches the handover.
3. Dot-source `scripts/env.ps1` in PowerShell so all pip/torch/hf/npm/tmp caches stay inside `F:\ENGINEERING PROJECTS\AEGIS\.cache`.
4. Current verified baseline: FastAPI backend + SQLite + 7-tab React 19/TypeScript/Vite frontend (`Inspect`, `Batch`, `Datasets`, `Models`, `Benchmarks`, `History`, `System`) + `backend/.venv` with `torch 2.16.0+cpu` and `torchvision 0.29.2+cpu`.
   - `ruff check backend/src backend/tests`: exit 0 (`All checks passed!`)
   - `pytest backend/tests -v`: exit 0 (`13 passed, 0 failed, 1 warning`)
   - `npm run build` (`tsc -b && vite build`): exit 0
5. Continue from the "Exact Next Task" recorded in `LIVE_PROGRESS.md`: run Playwright browser E2E verification across all 7 UI tabs against the live local backend and frontend.

Constraints:
- Static images only (no video / VIGIL).
- All project files, venvs, caches, databases, models, logs, and uploads must remain inside `F:\ENGINEERING PROJECTS\AEGIS`.
- Hardware: i7-10750H, ~7.83 GB RAM, GTX 1650 Max-Q 4 GB VRAM — preserve CPU fallback, lazy loading, bounded concurrency (`Semaphore(1)`), and memory-aware processing.
- Do not push to GitHub without explicit user authorisation.
- Never fabricate anomaly scores, benchmarks, or citations.
