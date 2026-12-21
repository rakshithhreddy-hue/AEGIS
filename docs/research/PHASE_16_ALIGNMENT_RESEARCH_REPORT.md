# AEGIS — Phase 16 Report: Hybrid Score Alignment & Per-Stage Pixel Calibration (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `40` train normal, `20+20` val, `30+30` test, `50` pixel masks, `0` duplicates, `0` leakage)
- **Script**: `scripts/phase16_alignment_experiment.py` (seed `42`, Stage 1 `512px/g32/b4096/sigma=8.0`, Stage 2 `512px` tiles / `0.25` overlap / `256px/g16/b4096`)
- **Recovered Artifacts (preserved unchanged)**:
  - Validation comparison: `data/reports/phase16_alignment_val.json` (`2026-12-21 10:57:13`, exit `0`)
  - Single frozen held-out test: `data/reports/phase16_alignment_final_test.json` (`2026-12-21 11:04:10`, exit `0`, strategy `zscore_blend_50`)

## 1. Research Question & Leakage Safeguards
- **Question**: Can validation-only per-stage pixel threshold calibration or z-score alignment eliminate the Phase 15 score-scale mismatch regression on held-out Pixel AP, IoU, and Dice while preserving Stage 1 image detection and Stage 2 AU-PRO gains?
- **Strict Protocol**:
  - `train/normal` used exclusively for detector fitting.
  - `val` (`n=40`, `20` pixel masks) used exclusively to estimate `mu1`, `sd1`, `mu2`, `sd2` and pixel thresholds (`thr_s1`, `thr_s2`, `thr_zb`, `thr_ab`).
  - Strategy **`zscore_blend_50`** was frozen before running a single held-out `test` evaluation.
  - Held-out `test` values were **never** used for fitting, alignment statistics, threshold selection, or strategy revision.
  - Note: `aligned_blend_50` is mathematically **affine-equivalent** to `zscore_blend_50` (`aligned = sd1 * zscore + mu1`) and is explicitly documented as such, not as an independent discovery.

## 2. Validation Comparison (`val`, `n=40`, `20` pixel masks)
Stage 1 image-level metrics preserved identically across all strategies: AUROC **`0.9650`**, AP **`0.9515`**, P/R/F1 **`0.9500 / 0.9500 / 0.9500`**, FPR **`0.0500`**, Stage 2 invoked **`50.0%`**.

| Strategy | Pixel AUROC | Pixel AP | AU-PRO | IoU | Dice |
|---|---:|---:|---:|---:|---:|
| `stage1_only` (Phase 13 baseline) | `0.9471` | `0.0764` | `0.8175` | `0.0583` | `0.1027` |
| `per_stage_threshold` | `0.9532` | `0.0980` | `0.8395` | **`0.0715`** | **`0.1259`** |
| **`zscore_blend_50` (frozen winner)** | **`0.9563`** | **`0.1123`** | **`0.8486`** | `0.0711` | `0.1248` |
| `aligned_blend_50` *(affine-equiv. to above)* | `0.9563` | `0.1123` | `0.8486` | `0.0711` | `0.1248` |

Frozen validation statistics (`phase16_alignment_val.json` == `phase16_alignment_final_test.json`):
`mu1=5.1459`, `sd1=2.1598`, `mu2=4.8278`, `sd2=1.9661`, `thr_s1=10.6235`, `thr_s2=10.2873`, `thr_zb=2.5463`, `thr_ab=10.6455`.

## 3. Single Final Held-Out `test` Evaluation (`n=60`, `30` pixel masks)

| Metric (`test`) | Phase 13 Baseline | Phase 15 Hybrid | **Phase 16 `zscore_blend_50`** | vs Phase 13 |
|---|---:|---:|---:|---|
| **Image AUROC / AP** | `0.9978 / 0.9978` | `0.9978 / 0.9978` | **`0.9978 / 0.9978`** | Preserved |
| **Image P / R / F1 / FPR** | `1.00 / 0.67 / 0.80 / 0.00` | `1.00 / 0.67 / 0.80 / 0.00` | **`1.00 / 0.67 / 0.80 / 0.00`** | Preserved |
| **Stage 2 Invoked** | `0%` | `33.3%` (20/60) | **`33.3%` (20/60)** | Skips 66.7% |
| **Pixel AUROC** | `0.9160` | `0.9146` | **`0.9194`** | **`+0.0034` (best)** |
| **AU-PRO** | `0.6903` | **`0.7306`** | **`0.7244`** | **`+0.0341` (+4.94%)** |
| **Pixel AP** | **`0.1328`** | `0.0935` | `0.1184` | `-0.0144` (-10.8%) |
| **Mean Pixel IoU** | **`0.0279`** | `0.0095` | `0.0213` | `-0.0066` (-23.7%) |
| **Mean Pixel Dice** | **`0.0475`** | `0.0180` | `0.0373` | `-0.0102` (-21.5%) |
| **Mean Latency** | **`105.57 ms`** | `258.00 ms` | `476.13 ms` | **`4.51×` slower** |
| **Process RSS** | **`420.8 MB`** | `420.1 MB` | `742.3 MB` | **`+321.5 MB`** |

## 4. Scientific Audit & Limitations
- **Confirmed hypothesis**: Z-score alignment recovered **+26.6% Pixel AP** (`0.0935 → 0.1184`), **2.24× IoU** (`0.0095 → 0.0213`), and **2.07× Dice** (`0.0180 → 0.0373`) over Phase 15 while achieving the **highest held-out Pixel AUROC (`0.9194`)** and retaining **+0.0341 AU-PRO** over Phase 13.
- **Limitations**:
  - Recovered `phase16_alignment_final_test.json` does not include separate pixel precision/recall fields.
  - Runtime RSS reached `742.3 MB` (holding both Stage 1 & Stage 2 maps in memory during evaluation) and latency rose to `476.1 ms` (`4.51×` vs Phase 13).
  - Hardened `scripts/phase16_alignment_experiment.py` after the run to explicitly reject empty/non-2D/NaN/Inf maps, zero/negative `sd`, spatial shape mismatches, and invalid `--strategy` values, and to record `strategy_requested`, `statistics_source`, `score_is_calibrated`, and `seed` metadata.

## 5. Promotion Decision: **REJECTED for Default Production Baseline**
- **Decision**: **Do NOT promote Phase 16** over **Phase 13 (`0e05bf5`)**.
- Although Phase 16 validates that score alignment fixes most of Phase 15's mismatch regression and achieves the best Pixel AUROC (`0.9194`), it still regresses held-out Pixel AP (`-10.8%`), IoU (`-23.7%`), and Dice (`-21.5%`) relative to Phase 13 at `4.51×` latency and `+321.5 MB` RSS.
- **Phase 13 (`0e05bf5`) remains the verified production baseline.**

## 6. Reproduction Commands
```powershell
.\backend\.venv\Scripts\python.exe scripts\phase16_alignment_experiment.py --output data\reports\phase16_alignment_val.json
.\backend\.venv\Scripts\python.exe scripts\phase16_alignment_experiment.py --include-test --strategy zscore_blend_50 --output data\reports\phase16_alignment_final_test.json
```
