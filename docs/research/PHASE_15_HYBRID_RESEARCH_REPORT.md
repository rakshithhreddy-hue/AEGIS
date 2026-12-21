# AEGIS — Phase 15 Report: Hybrid Two-Stage Detection & Localisation (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `40` train normal, `20+20` val, `30+30` test, `50` pixel masks, `0` duplicates, `0` leakage)
- **Script & Reports**: `scripts/phase15_hybrid_experiment.py`, `data/reports/phase15_hybrid_val.json`, `data/reports/phase15_hybrid_final_test.json`
- **Architecture**:
  - **Stage 1 (image-level gating)**: Phase 13 full-image detector (`mobilenet_v3_small_v1` + `patchcore_lite`, `512px / g32 / bank=4096 / recall_at_min(0.95) / smooth sigma=8.0`).
  - **Stage 2 (conditional localisation)**: Overlap-aware tiling (`512px` tiles, `0.25` overlap, `256px/g16/bank=4096`), invoked **only** when Stage 1 flags an image as anomalous. Never alters Stage 1 image decisions.

## 1. Validation Comparison (`val`, `n=40`, `20` pixel masks)

| Metric (`val`) | Phase 13 Baseline | Phase 14 Standalone Tiling | **Phase 15 Hybrid** | vs Phase 13 |
|---|---:|---:|---:|---|
| **Image AUROC** | `0.9650` | `0.8275` | **`0.9650`** | Preserved |
| **Image AP** | `0.9515` | `0.8437` | **`0.9515`** | Preserved |
| **Image P / R / F1 / FPR** | `0.95 / 0.95 / 0.95 / 0.05` | `0.63 / 0.95 / 0.76 / 0.55` | **`0.95 / 0.95 / 0.95 / 0.05`** | Preserved |
| **Pixel AUROC** | `0.9471` | `0.9538` | **`0.9532`** | `+0.0061` |
| **Pixel AP** | `0.0764` | `0.0947` | **`0.0980`** | **`+0.0216` (+28.3%)** |
| **AU-PRO** | `0.8175` | `0.8415` | **`0.8395`** | **`+0.0220`** |
| **Mean Pixel IoU / Dice** | `0.0583 / 0.1027` | `0.0692 / 0.1223` | **`0.0737 / 0.1291`** | **`+26.4%` / `+25.7%`** |
| **Stage 2 Invoked** | `0%` | `100%` | **`50.0%` (20/40)** | Skips Stage-1 normal |
| **Process RSS** | `420.8 MB` | `529.3 MB` | **`420.1 MB`** | Zero RAM growth |
| **Mean Latency** | `105.63 ms` | `426.96 ms` | `363.68 ms` (`119.7 ms` S1) | `-63.3 ms` vs Phase 14 |

## 2. Single Final Held-Out `test` Evaluation (`n=60`, `30` pixel masks)

| Metric (`test`) | Phase 13 Baseline | **Phase 15 Hybrid** | Change |
|---|---:|---:|---|
| **Image AUROC / AP** | **`0.9978 / 0.9978`** | **`0.9978 / 0.9978`** | Preserved |
| **Image P / R / F1 / FPR** | **`1.00 / 0.67 / 0.80 / 0.00`** | **`1.00 / 0.67 / 0.80 / 0.00`** | Preserved |
| **Stage 2 Invoked** | `0%` | **`33.3%` (20/60)** | Skips 66.7% of tiling |
| **Mean Latency** | **`105.57 ms`** | `258.00 ms` (`104.72 ms` S1) | `2.44×` vs Phase 13 |
| **AU-PRO** | `0.6903` | **`0.7306`** | **`+0.0403` (+5.84%)** |
| **Pixel AUROC** | **`0.9160`** | `0.9146` | `-0.0014` |
| **Pixel AP** | **`0.1328`** | `0.0935` | **`-0.0393` (-29.6%)** |
| **Mean Pixel IoU** | **`0.0279`** | `0.0095` | **`-0.0184` (-65.9%)** |
| **Mean Pixel Dice** | **`0.0475`** | `0.0180` | **`-0.0295` (-62.1%)** |

## 3. Root Cause & Decision
- **Decision**: **DO NOT PROMOTE** Phase 15 over Phase 13 (`0e05bf5`) as the production baseline because held-out `test` Pixel AP (`-29.6%`), IoU (`-65.9%`), and Dice (`-62.1%`) regressed.
- **Why `val` passed while `test` regressed**:
  1. **Score-scale mismatch**: Stage 1 (`normal_mean=9.4289`) and Stage 2 (`normal_mean=9.2281`) produce uncalibrated scores on different scales. Applying a single `val`-selected threshold (`10.2873`) to mixed Stage 1 (unflagged) and Stage 2 (flagged) maps severely hurt `test` IoU/Dice.
  2. **Threshold-free AU-PRO still rose (`0.6903 → 0.7306`, `+0.0403`)**, confirming that Stage 2 tiling captures better per-region defect overlap when invoked on flagged images.
- **Next Milestone (Phase 16 candidate)**: Apply **per-stage pixel threshold calibration** (separate `val`-calibrated thresholds or z-score normalization for Stage 1 vs Stage 2 maps) before blending.
