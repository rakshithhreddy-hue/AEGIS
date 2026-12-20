# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-20T13:16+05:30`
**Project Root (ONLY authorised location)**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` (local commits only — **NOT pushed** to GitHub)

## Mandatory Incoming Handshake for Next Agent
Before editing any file:
1. Run `git status` and `git log -n 8 --oneline`.
2. Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/handovers/CURRENT_PHASE.md`, `docs/handovers/PHASE_HISTORY.md`, `docs/project/REQUIREMENT_TRACEABILITY.md`, and `docs/quality/DEFECT_REGISTER.md`.
3. Run `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"` to confirm environment & host RAM/disk.
4. Preserve all existing changes; never reset, stash, discard, or push to GitHub without explicit user authorisation.

## Verified Current Capabilities
- FastAPI + SQLite (WAL + additive migrations) + React 19/TypeScript/Vite 7-tab UI (`Inspect`, `Batch`, `Datasets`, `Models`, `Benchmarks`, `History`, `System`).
- `multiscale_texture_v1` (verified) and `mobilenet_v3_small_v1` (cached `9.83 MB` in `.cache/torch/hub/checkpoints/mobilenet_v3_small-047dcff4.pth`, verified on CPU: `2.89×` separation, `19.6ms` warm, `+272.6 MB` RSS).
- `padim_lite` & `patchcore_lite`, draft/fit/activate/deactivate/SHA-256 verify lifecycle.
- Evaluation: Image AUROC/AP/P/R/F1/FPR/FNR, **Pixel AUROC/AP, hardened AU-PRO (`pro_auc`), IoU, Dice**, threshold sweep, `val`-only threshold promotion, reproducible CLI `scripts/run_benchmark.py --output ... --csv ...`.
- Preprocessing: letterbox + inverse coordinate map + overlap-aware Hann tiling (edge cases tested).
- Experimental `backend/src/aegis/engines/structural.py` (`StructuralLayoutChecker`) with `fg_mode` and input validation (scale, lighting, missing/extra/displaced tested).
- Ops: `doctor.ps1` (10/10 PASS), `verify_all.ps1` (**24 passed, 1 warning**, Ruff 0, build 995ms, EXIT 0), `verify_e2e.py` (7/7 screenshots), `backup.ps1`, `restore.ps1`.
- Phase 5 research: `docs/research/PHASE_5_RESEARCH.md`.

## Remaining Gated Tasks
1. `AEGIS-REQ-13`: Obtain user approval/license acknowledgement to place a permitted real industrial dataset subset (e.g., MVTec AD single category, CC BY-NC-SA 4.0) inside `data/datasets/`, then run `scripts/run_benchmark.py` for real image+pixel benchmarks.
2. `AEGIS-REQ-07`: Verify `resnet18_v1` only when free RAM > `2.0 GB`.
3. `AEGIS-REQ-14`: Advance from experimental `structural.py` layout checks to logical-constraint reasoning once MVTec LOCO AD subset is available.
4. `AEGIS-REQ-15`: WinCLIP/AnomalyCLIP/DINOv2 remain resource-blocked at `<2 GB` free RAM.

## Exact Verification Commands
```powershell
& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"
& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"
```
