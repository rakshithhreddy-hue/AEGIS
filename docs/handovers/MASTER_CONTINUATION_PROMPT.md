# AEGIS — Master Continuation Prompt

Resume **AEGIS — Spatial Intelligence** at the only authorised root:
`F:\ENGINEERING PROJECTS\AEGIS`

## Mandatory Startup Handshake
1. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/handovers/CURRENT_PHASE.md`, `docs/handovers/PHASE_HISTORY.md`, `docs/project/REQUIREMENT_TRACEABILITY.md`, and `docs/quality/DEFECT_REGISTER.md`.
2. Run `git status` and `git log -n 5 --oneline` to verify the repository matches the handover.
3. Check available RAM and `F:` disk space before loading neural models.
4. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"` to verify the local runtime.
5. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"` whenever code changes are made.

## Current Verified Architecture
- FastAPI backend (`backend/src/aegis/`), SQLite (WAL + safe additive migrations), React 19 + TypeScript + Vite frontend (`frontend/src/`).
- Engines: `ingestion`, `quality`, `preprocessing` (letterbox + inverse map + overlap tiling + Hann stitching), `features` (`multiscale_texture_v1`, `mobilenet_v3_small_v1` verified on CPU, `resnet18_v1` lazy interface), `anomaly` (`padim_lite`, `patchcore_lite`), `spatial`, `evaluation` (image + pixel metrics + threshold sweep), `datasets` (manifests, SHA-256, duplicate & leakage detection).
- Services: `models` (draft/fit/activate/deactivate/SHA-256 verify), `inspection` (reliability states, abstention, review notes), `batch` (bounded `Semaphore(1)`, cancellation, restart recovery, JSON/CSV export).
- Frontend tabs: `Inspect`, `Batch`, `Datasets`, `Models`, `Benchmarks`, `History`, `System`.
- Ops scripts: `env.ps1`, `start_dev.ps1`, `doctor.ps1`, `verify_all.ps1`, `verify_e2e.py`, `backup.ps1`, `restore.ps1`, `run_benchmark.py`.

## Hard Rules
- Strictly **image-only** (no video, no VIGIL, no hardware integration).
- Keep all AEGIS files strictly inside `F:\ENGINEERING PROJECTS\AEGIS`.
- Do **not** push to GitHub without explicit user authorisation.
- Never reset/discard/stash uncommitted changes.
- Never fabricate scores, confidence percentages, datasets, or test results.
