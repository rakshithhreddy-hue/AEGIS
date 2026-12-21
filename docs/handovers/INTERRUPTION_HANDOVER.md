# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-21T17:01+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` | **Previous Verified Commit**: `8026707` (Phase 17 verified & documented locally, **NOT pushed** to GitHub)

See `docs/research/PHASE_16_ALIGNMENT_RESEARCH_REPORT.md` and `docs/research/PHASE_17_EXPERIMENTAL_VALIDATION_REPORT.md` for complete results.

- **Latest Result**: Phase 17 proved `StructuralLayoutChecker` stays `EXPERIMENTAL` (`FPR 0.50`, `DEF-016`) and discovered `LightweightNoveltyDetector` default threshold `2.0` fails (`R 0.0667`, `DEF-015`), while **`val`-calibrated threshold `1.2279`** achieves held-out `test` **AUROC `0.9511`, AP `0.9429`, Recall `1.0000`, F1 `0.9375`** (`34.68 ms`). `verify_all.ps1` **EXIT 0** (`42 passed`, build `878ms`).
- **Next Recommended Action**: Integrate validation-calibrated novelty OOD/disagreement warning into inspection pipeline (or verify `resnet18_v1` once free RAM exceeds `2.0 GB`).
