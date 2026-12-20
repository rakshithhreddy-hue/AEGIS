# AEGIS — Agent Handover

- **Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
- **Branch**: `master` (local commits only — **not pushed** to `origin/master`)
- **Last Phase**: Phase 4 — Pixel Metrics, Tiling, Evidence Exports, Model Integrity Verify & Ops Automation
- **Requirement Progress**: Historical `11/13 (84.6%)` preserved; full 24-requirement inventory at **19/24 (79.2%) verified**.

## Key Entrypoints & Commands
- Full verification: `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"`
- Non-destructive backup: `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\backup.ps1" -Label "checkpoint"`
- Safe restore (staging): `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\restore.ps1" -BackupZip <path>`
- Live 7-tab E2E: `.\backend\.venv\Scripts\python.exe scripts\verify_e2e.py`
- Start dev: `.\scripts\start_dev.ps1`

## Important Constraints
- Static images only (no video / VIGIL / hardware).
- Keep all AEGIS files strictly inside `F:\ENGINEERING PROJECTS\AEGIS`.
- Do not push to GitHub without explicit user authorisation.
- Host RAM was `1.10 GB free` during Phase 4 — keep `mobilenet_v3_small_v1` (`9.83 MB`) as the verified neural extractor and defer `resnet18_v1` until free RAM > 2 GB.
