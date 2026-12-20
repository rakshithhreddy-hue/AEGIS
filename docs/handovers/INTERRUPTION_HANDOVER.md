# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-20T12:35+05:30`
**Project Root (ONLY authorised location)**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` (local commits only — **NOT pushed** to GitHub)

## Mandatory First Action for Next Agent
Perform an incoming handshake **before** modifying any file:
1. Run `git status` and `git log -n 6 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/handovers/CURRENT_PHASE.md`, `docs/project/REQUIREMENT_TRACEABILITY.md`, and `docs/quality/DEFECT_REGISTER.md`.
3. Check available RAM and `F:` disk space (`scripts/doctor.ps1`).
4. Never reset, stash, discard, or overwrite uncommitted work. Do **not** push to GitHub without explicit user authorisation.

## What AEGIS Is
Local-first, **image-only** industrial static-image visual anomaly detection, localisation, investigation, evaluation, and quality intelligence platform. Video/VIGIL/hardware integration are explicitly out of scope.

## What Is Already Completed & Working
- FastAPI backend + SQLite (WAL + safe column migrations) + React 19/TypeScript/Vite 7-tab UI (`Inspect`, `Batch`, `Datasets`, `Models`, `Benchmarks`, `History`, `System`).
- Secure image ingestion, quality gating, letterbox preprocessing + exact inverse coordinate mapping + overlap-aware Hann tiling.
- Feature extractors: `multiscale_texture_v1` (verified), `mobilenet_v3_small_v1` (official `9.83 MB` weights cached in `.cache/torch`, verified on CPU: `2.89×` separation, `19.6ms` warm, `+272.6 MB` RSS), `resnet18_v1` (lazy interface ready; deferred at `<2 GB` free RAM).
- Detectors: `padim_lite`, `patchcore_lite`.
- Model lifecycle: draft, fit, activate, deactivate, SHA-256 artifact integrity verification (`/verify` + pre-load block).
- Evaluation & benchmarking: Image AUROC/AP/P/R/F1/FPR/FNR, **Pixel AUROC/AP, AU-PRO (`pro_auc`), IoU, Dice**, threshold stability sweep, `val`-only threshold tuning & promotion, reproducible CLI (`scripts/run_benchmark.py --output ... --csv ...`).
- Experimental structural component checker (`backend/src/aegis/engines/structural.py`): detects missing, extra, and displaced foreground components (`EXPERIMENTAL` — explicitly separated from texture detectors & logical semantic reasoning).
- Batch processing: bounded sequential `Semaphore(1)`, cancellation, restart recovery, JSON/CSV exports.
- Inspection exports: JSON report, Regions CSV, Evidence ZIP bundle.
- Ops scripts: `env.ps1`, `start_dev.ps1`, `doctor.ps1` (10/10 PASS), `verify_all.ps1`, `verify_e2e.py` (7/7 screenshots), `backup.ps1`, `restore.ps1` (drill verified).
- Phase 5 research report: `docs/research/PHASE_5_RESEARCH.md`.

## What Must NOT Be Repeated
- Do not re-download `mobilenet_v3_small-047dcff4.pth` (already cached in `.cache/torch/hub/checkpoints/`).
- Do not recreate `AGENTS.md`, `doctor.ps1`, `verify_all.ps1`, `backup.ps1`, `restore.ps1`, or `PHASE_5_RESEARCH.md`.

## What Is Still Pending / Resource-Gated
1. `AEGIS-REQ-07`: `resnet18_v1` weights deferred until free RAM > `2.0 GB` (was `1.24 GB` free).
2. `AEGIS-REQ-13`: `data/datasets/` is empty; place a permitted real industrial dataset subset (e.g., MVTec AD or VisA category, respecting its license) inside `data/datasets/` and run `scripts/run_benchmark.py`.
3. `AEGIS-REQ-14`: `structural.py` is implemented and unit-tested as **EXPERIMENTAL**; full MVTec LOCO AD logical-constraint reasoning is future work.
4. `AEGIS-REQ-15`: WinCLIP/AnomalyCLIP/DINOv2 remain **resource-blocked** at `<2 GB` free RAM.

## Verification Commands
```powershell
& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"
& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"
```
