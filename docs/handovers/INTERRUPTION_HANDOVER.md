# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-21T10:47+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` | **Previous Verified Commit**: `0e05bf5` (Phase 14 documented locally, **NOT pushed** to GitHub)

See `docs/research/PHASE_14_TILING_RESEARCH_REPORT.md` for the `val`-only overlap-aware tiling experiment and why Phase 13 (`0e05bf5`) remains the baseline.

- **Latest Result**: Standalone overlap-aware tiling improved `val` pixel localisation (`Pixel AP 0.0764→0.0947`, `AU-PRO 0.8175→0.8415`, `IoU 0.0583→0.0692`), **but** regressed image-level detection (`AUROC 0.9650→0.8275`, `FPR 0.05→0.55`) with `4.04×` latency (`427 ms`). **Rejected**; `test` untouched.
- **Next Recommended Action**: Test a hybrid two-stage pipeline (Phase 13 full-image gating + tiled localisation only on anomalous images).
