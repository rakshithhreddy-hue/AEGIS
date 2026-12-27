# AEGIS — Phase 54 Clean-Room Windows Installation & Pilot Rehearsal Report

**Date**: `2026-12-27`  
**Clean-Room Checkout**: `F:\ENGINEERING PROJECTS\AEGIS\.cache\phase54_cleanroom\checkout`  
**Cloned Commit**: `5f818d80f4d0fb44e13fa9a246eccd8de5723b9c` (`origin/main` & `origin/master`)  
**Host Resources**: `FreeRAM_GB=1.62` / `TotalRAM_GB=7.83`; `FreeDisk_GB=187.31`

---

## 1. Clean-Room Installation Evidence

| Step | Command / Action | Result |
|---|---|---|
| Fresh GitHub Clone | `git clone --depth 1 --branch main https://github.com/rakshithhreddy-hue/AEGIS.git` | **EXIT 0** (`HEAD == 5f818d80f4d0fb44e13fa9a246eccd8de5723b9c`) |
| Fresh Backend Venv | `python -m venv backend\.venv` + `pip install -r backend\requirements.txt` + `pip install --no-deps -e backend` | **EXIT 0** (`2m24s`, `FASTAPI=0.168.5`, isolated `checkout\backend\.venv\Scripts\python.exe`) |
| Fresh Frontend Install & Build | `npm ci --silent && npm run build` | **EXIT 0** (`19s`, `tsc -b && vite build`, `847ms`) |
| Clean-Room Ruff | `checkout\backend\.venv\Scripts\ruff.exe check backend/src backend/tests` | **EXIT 0** (`All checks passed!`) |
| Clean-Room Pytest | `checkout\backend\.venv\Scripts\pytest.exe backend/tests -q` (with `AEGIS_ROOT`/`TMP`/`TEMP`/`TMPDIR` scoped inside checkout) | **EXIT 0** (**`58 passed, 2 skipped, 1 warning in 42.41s`**) |
| Asset Archive Verification | `Get-FileHash .cache\backups\aegis_full_assets_p28.zip -Algorithm SHA256` | **Exact Match**: `6138357752F0218792596A0FC4CA72164E35E7CE5721042BC49B8EBF9CF33D8F` |
| Clean-Room Live Pilot Smoke | Restore `aegis_full_assets_p28.zip` → start uvicorn `127.0.0.1:8054` → `GET /api/v1/health` → `POST /api/v1/datasets/register` (`visa_pcb2`) → SQLite integrity check | **EXIT 0** (`20s`, `status: ok`, `visa_pcb2` `140` items registered, `PRAGMA integrity_check = ok`, `0` FK errors, `db_datasets_count: 1`) |

*Note*: The 2 skipped tests in the clean checkout are `test_phase29_recovery_and_ops.py::{test_restored_datasets_and_manifests_operational, test_real_cpu_inference_smoke_on_restored_assets}`, which require the optional `.cache/restore_staging_p28` dataset directory—confirming clean-room isolation from the original developer workspace.

## 2. Final Release Decision

**`C. CONDITIONAL PILOT — SPECIFIED LIMITATIONS`** (Supervised Local Windows Pilot):
- Reproducible fresh installation from GitHub verified on Windows (`Python 3.12.2`, `Node v24.21.0`).
- **Scope Limitations**: Same-host clean checkout (not a separate physical machine); `DEF-010` (`resnet18_v1`) remains blocked on `> 2.0 GB` free RAM; `DEF-012` upstream `StarletteDeprecationWarning`; `DEF-016` experimental structural checker; no auth/RBAC for multi-user networks.
- **Unattended Production Deployment**: **`NO-GO`**.
