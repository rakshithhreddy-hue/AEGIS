# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-21T10:53+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` | **Previous Verified Commit**: `05f50e3` (Phase 15 documented locally, **NOT pushed** to GitHub)

See `docs/research/PHASE_15_HYBRID_RESEARCH_REPORT.md` for complete `val` and held-out `test` hybrid two-stage results and why Phase 13 (`0e05bf5`) remains the production baseline.

- **Latest Result**: Phase 15 hybrid preserved Image AUROC `0.9978` / FPR `0.0000` (Stage 2 invoked `33.3%`) and improved held-out **AU-PRO `0.6903 → 0.7306`**, but regressed Pixel AP (`0.1328 → 0.0935`) and IoU (`0.0279 → 0.0095`) due to Stage 1/Stage 2 score-scale mismatch with a single pixel threshold. **Not promoted.**
- **Next Recommended Action**: **Phase 16** — separate per-stage pixel threshold calibration / z-score alignment strictly on `val`.
