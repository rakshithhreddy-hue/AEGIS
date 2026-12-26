# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-26T14:52+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` | **HEAD**: `78f0c5f` (ahead 2 of `origin/master`, **NOT pushed** to GitHub)
**Last Verified Engineering Commit**: `78f0c5f` (Phase 21 `calibrate_novelty_record()` + `test_phase21.py`, `verify_all.ps1` EXIT 0, `47 passed`)

- **Completed This Session**:
  - `.\scripts\doctor.ps1` -> **PASS** (exit 0).
  - Extracted `visa_pcb2` (`train=40`, `val=20+20`, `test=30+30`) from `data/datasets/VisA_20220922.tar` into `data/datasets/visa_pcb2`.
  - Ran Phase 22 generalisation benchmark (`mobilenet_v3_small_v1` + `patchcore_lite`, 512px/grid32/bank4096, `recall_at_min`, `sigma=8.0`) -> `reports/benchmarks/phase22_visa_pcb2_baseline.json` & `.csv`:
    - `val`: AUROC `0.6550`, AP `0.7241`, P `0.5588`, R `0.9500`, F1 `0.7037`, FPR `0.7500`, FNR `0.0500`, latency `90.67 ms`.
    - `test`: AUROC `0.6178`, AP `0.6823`, P `0.5306`, R `0.8667`, F1 `0.6582`, FPR `0.7667`, FNR `0.1333`, latency `91.57 ms`, RSS `417.2 MB`.
  - `.\scripts\verify_all.ps1` -> **PASS** (exit 0; Ruff PASS, Pytest `47 passed, 1 warning in 23.68s`, Frontend build `854ms`).
- **Current Hardware / Blockers**:
  - Free RAM: `1.33 - 1.38 GB` / `7.83 GB` total -> `resnet18_v1` (`AEGIS-REQ-07`, `DEF-010`) remains blocked until free RAM > `2.0 GB`.
- **Next Recommended Action**:
  - Investigate `visa_pcb2` accuracy gap (e.g., `multiscale_texture_v1` vs `mobilenet_v3_small_v1`, or `youden` vs `recall_at_min`), or verify `resnet18_v1` when free RAM > `2.0 GB`.
