# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-21T16:57+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` | **Previous Verified Commit**: `2c6ce2d` (Phase 16 verified & documented locally, **NOT pushed** to GitHub)

See `docs/research/PHASE_16_ALIGNMENT_RESEARCH_REPORT.md` for recovered `val` and held-out `test` Phase 16 results, leakage audit, and why Phase 13 (`0e05bf5`) remains the production baseline.

- **Latest Result**: Phase 16 `zscore_blend_50` preserved Image AUROC `0.9978` / FPR `0.0000`, achieved best Pixel AUROC **`0.9194`** and AU-PRO **`0.7244`** (`+0.0341` vs P13), recovered AP `0.0935 → 0.1184` and IoU `0.0095 → 0.0213`, but remained below Phase 13 (`AP 0.1328`, `IoU 0.0279`, `Dice 0.0475`) at `476.1 ms` / `742.3 MB` RSS. **Not promoted.** `verify_all.ps1` **EXIT 0** (`40 passed`, build `1.55s`).
- **Next Recommended Action**: Validate `AEGIS-REQ-14` (`engines/structural.py`) or `AEGIS-REQ-15` (`engines/novelty.py`) on VisA PCB1 (`val`-first), or verify `resnet18_v1` once free RAM exceeds `2.0 GB`.
