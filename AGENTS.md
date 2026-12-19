# AGENTS.md — AEGIS (Spatial Intelligence)

Permanent operating instructions for AI coding agents working in `F:\ENGINEERING PROJECTS\AEGIS`.

## 1. Identity & Strict Scope
- **Project**: AEGIS — Spatial Intelligence (industrial static-image visual anomaly detection, localisation, investigation, evaluation, and quality intelligence).
- **Image-only**: Do **not** implement video processing, VIGIL, or hardware integration.
- **Only authorised root**: `F:\ENGINEERING PROJECTS\AEGIS`. Keep all source code, venvs, caches (`.cache/`), model weights (`.cache/torch/`), datasets (`data/datasets/`), SQLite DB (`data/db/`), uploads, reports, logs, temp files, and browser test artifacts strictly inside this directory.

## 2. Environment & Hardware Constraints
- Dot-source `scripts/env.ps1` in PowerShell so pip/torch/hf/npm/tmp caches stay inside `F:\ENGINEERING PROJECTS\AEGIS\.cache`.
- Host hardware: i7-10750H, **7.83 GB RAM (~1.5–2.5 GB free)**, GTX 1650 Max-Q 4 GB VRAM.
- Preserve CPU fallback, lazy imports, lazy single-model caching, bounded concurrency (`threading.Semaphore(1)` for batches), and explicit model unloading.
- Never run memory-intensive frontend builds and neural inference benchmarks simultaneously.

## 3. Architecture & Quality Rules
- Modular monolith: FastAPI backend (`backend/src/aegis/`), SQLite (WAL + safe additive column migrations), React 19 + TypeScript + Vite frontend (`frontend/src/`).
- Tab components (`BatchTab.tsx`, `DatasetsTab.tsx`, `BenchmarksTab.tsx`) live directly under `frontend/src/`.
- Strictly confine all file paths with `ensure_within_root()` and sanitize filenames with `sanitize_filename()`.
- Verify model artifact SHA-256 checksums before deserializing pickle artifacts.
- Never fabricate anomaly scores, benchmarks, confidence percentages, datasets, or test results. Youden/F1 threshold selection is **not** probability calibration.

## 4. Required Verification Commands
- Backend lint: `.\backend\.venv\Scripts\ruff.exe check backend/src backend/tests`
- Backend tests: `.\backend\.venv\Scripts\pytest.exe backend/tests -v`
- Frontend build: `cd frontend && npm run build` (`tsc -b && vite build`)

## 5. Git & Continuous Execution Safety
- Never reset, stash, discard, overwrite, or delete uncommitted user changes.
- Never push to GitHub without explicit user authorisation.
- Update `docs/handovers/LIVE_PROGRESS.md`, `CURRENT_PHASE.md`, `AGENT_HANDOVER.md`, `REQUIREMENT_TRACEABILITY.md`, and `docs/quality/DEFECT_REGISTER.md` at verified checkpoints.
- Continue working through successive unblocked tasks during autonomous sessions until acceptance criteria are met or a real blocker stops progress.
