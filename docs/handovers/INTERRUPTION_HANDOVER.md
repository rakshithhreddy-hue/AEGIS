# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-21T10:26+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` | **Previous Verified Commit**: `2f1bf9f` (Phase 12 verified locally, **NOT pushed** to GitHub)

See `docs/handovers/FINAL_CONTEXT_HANDOVER.md` and `docs/research/PHASE_12_PIXEL_CALIBRATION_REPORT.md` for complete context, benchmark tables, hardware constraints, and verified Phase 12 results.

- **Latest Verified Result**: Phase 12 `--calibrate-pixel` on VisA PCB1 held-out `test` (`512px/g32/b4096/recall_at_min`) improved **IoU `0.0238 → 0.0279` (+17.2%)** and **Dice `0.0392 → 0.0474` (+20.9%)** while preserving Image AUROC **`0.9978`**, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, and AU-PRO **`0.6876`**. `verify_all.ps1` **EXIT 0** (`36 passed`, build `1.24s`).
- **Commands**: `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"` and `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"`.
