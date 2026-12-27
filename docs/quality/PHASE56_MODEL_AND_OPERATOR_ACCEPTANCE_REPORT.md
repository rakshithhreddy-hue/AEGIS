# AEGIS — Phase 56 Independent Model Validation & Clean-Room Acceptance Report

**Date**: `2026-12-27`  
**Clean-Room Checkout**: `F:\ENGINEERING PROJECTS\AEGIS\.cache\phase54_cleanroom\checkout`  
**Source Commit**: `017f136dce37c081d493d5d4cc4fe5859aeb3340` (`origin/main` & `origin/master`)  
**Host Resources**: `FreeRAM_GB=1.29` / `TotalRAM_GB=7.83`; `FreeDisk_GB=187.31`

---

## 1. Independent Clean-Room `visa_pcb2` Validation (`multiscale_texture_v1` + `patchcore_lite`)

Configuration: `512px`, `grid_size=32`, `max_memory_patches=4096`, `train=40` normal images, `calibration=youden` (`val`-only), `calibrate_pixel=true`, `pixel_smooth_sigma=8.0`.

| Metric | Validation (`n=40`: 20 norm / 20 anom) | Test (`n=60`: 30 norm / 30 anom) |
|---|---|---|
| Image AUROC | **`0.8950`** | **`0.9367`** |
| Image AP | **`0.9152`** | **`0.9390`** |
| Precision | `0.8947` | `0.7368` |
| Recall | `0.8500` | `0.9333` |
| F1 | `0.8718` | `0.8235` |
| FPR / FNR | `0.1000` / `0.1500` | `0.3333` / `0.0667` |
| Confusion Matrix (TP/TN/FP/FN) | `17 / 18 / 2 / 3` | `28 / 20 / 10 / 2` |
| Pixel AUROC | `0.9445` | `0.9224` |
| Pixel AP | `0.2202` | `0.3147` |
| AU-PRO | `0.7925` | `0.7749` |
| Mean Pixel IoU / Dice | `0.1353` / `0.2212` | `0.1836` / `0.2834` |
| Mean Latency (ms) | `319.78` | `306.24` |

- **Process RSS**: `141.9 MB`
- **Leakage & Duplicates**: `duplicate_count: 0`, `leakage_hash_count: 0`
- **Threshold Provenance**: `selected_threshold=2.986391544342041` (`youden_j` on `val`), `selected_pixel_threshold=2.7372641544188223` (`pixel_dice_max` on `val`), `score_is_calibrated=false`.
- **Reproducibility**: **Exact 4-decimal match** with Phase 23 benchmark (`reports/benchmarks/phase23_visa_pcb2_texture_youden.json`) from a completely independent clean-room Windows checkout.

## 2. Final Release Decision

- **Academic / Research**: **`GO`**
- **Supervised Local Windows Pilot**: **`CONDITIONAL GO`** (human review required; `DEF-010` blocked on RAM `> 2.0 GB`; `DEF-012` upstream warning; `DEF-016` experimental; no auth/RBAC)
- **Unattended Production Deployment**: **`NO-GO`**
