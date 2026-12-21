# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-21T09:36+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` (local commits only — **NOT pushed** to GitHub)

## Verified State
- **Phase 10 Complete**: Added validation-only `recall_at_min`, `precision_at_min`, and `max_fnr` threshold calibration (`engines/evaluation.py` + `scripts/run_benchmark.py` + `test_phase10.py`).
- **Real VisA PCB1 Results (`test`, `n=60`, `30` pixel masks)**:
  - `256px / g16 / youden`: Image AUROC `1.0000`, AP `1.0000`, Recall `0.7667`, F1 `0.8679`, FPR `0.0000`, Pixel AUROC `0.8792`, AU-PRO `0.5839`, `25.3 ms`.
  - `512px / g32 / recall_at_min(0.95)`: Image AUROC `0.9522`, Recall **`0.9000`**, F1 **`0.9000`**, FNR **`0.1000`**, Pixel AUROC **`0.9035`**, AU-PRO **`0.6518`**, `62.3 ms`, `419.7 MB` RSS.
- **Verification**: `doctor.ps1` **10/10 PASS**, `verify_all.ps1` **EXIT 0** (Ruff `0`, Pytest **32/32 passed**, Frontend build `1.64s`).

## Next Recommended Task
Test `256px / g16` with `recall_at_min(0.95)` and investigate raising `patchcore_lite` memory bank size for `512px / g32`.
