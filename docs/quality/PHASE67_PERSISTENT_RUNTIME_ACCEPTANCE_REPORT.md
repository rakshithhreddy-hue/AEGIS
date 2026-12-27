# AEGIS — Phase 67 Persistent Runtime Acceptance Report

**Date**: `2026-12-27`  
**Starting Checkpoint**: `00187031d305201fd231469ec9b1cb3338c33c6c` (`origin/main` & `origin/master`)

---

## 1. Persistent-File SQLite Restart & Backup Test

Added [test_phase67_persistent_runtime.py](file:///F:/ENGINEERING%20PROJECTS/AEGIS/backend/tests/test_phase67_persistent_runtime.py) exercising a real on-disk SQLite file (not `:memory:`):

1. **Session 1**: Persists `visa_pcb1` recommendation run, approves via `approve_recommendation_run()`, promotes draft to `ready`, activates via `activate_model()`, persists `visa_pcb2` `INSUFFICIENT_PERFORMANCE` model, closes session, and disposes SQLAlchemy engine.
2. **Backup & Integrity**: Copies DB file to isolated backup, verifies **exact SHA-256 parity**, `PRAGMA integrity_check == [('ok',)]`, and `PRAGMA foreign_key_check == []`.
3. **Session 2 (Simulated Restart)**: Opens fresh engine/session against persistent file, verifies `visa_pcb1` remains active with intact provenance, verifies `activate_model('p67_pcb2_bad')` raises `AnomalyModelError(INSUFFICIENT_PERFORMANCE)` while preserving `visa_pcb1` active, and verifies `ModelCache.get()` blocks `p67_pcb2_bad` before `BaseAnomalyDetector.load()`.

## 2. Official Verification (`.\scripts\verify_all.ps1` — **exit `0`**, `1m44s`)

- **Ruff** (`backend/src backend/tests`): **`All checks passed!`**
- **Pytest**: **`90 passed, 1 warning in 90.53s`** (`+1` over Phase 66 baseline of `89`)
- **Frontend** (`tsc -b && vite build`): **`✓ built in 919ms`** (`index-CtU4Zno8.js 280.94 kB`)

## 3. Release Decision

- **Academic / Research**: **`GO`**
- **Supervised Local Windows Pilot**: **`CONDITIONAL GO`** (`DEF-010` ResNet18 & Browser E2E RAM-blocked; `DEF-012` upstream warning; `visa_pcb2` remains `INSUFFICIENT_PERFORMANCE`)
- **Unattended Production Deployment**: **`NO-GO`**
