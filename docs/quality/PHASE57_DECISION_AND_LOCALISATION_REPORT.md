# AEGIS — Phase 57 Decision Reliability & Spatial Localisation Report

**Date**: `2026-12-27`  
**Environment**: `.cache/phase54_cleanroom/checkout` (CPU-only, `multiscale_texture_v1` + `patchcore_lite`, `512px`/`grid32`/`bank4096`)  
**Data Governance**: **Validation-only** (`visa_pcb2` `train=40` normal, `val=20` normal + `20` anomaly). Phase 56 `test` split remained **frozen & untouched**.

---

## 1. Operating-Point Trade-Offs (`visa_pcb2` `val`, `n=40`)

| Policy | Threshold | Precision | Recall | F1 | FPR | FNR | TP/TN/FP/FN |
|---|---:|---:|---:|---:|---:|---:|---|
| `youden` | `3.0539` | `0.8947` | `0.8500` | **`0.8718`** | **`0.1000`** | `0.1500` | `17 / 18 / 2 / 3` |
| `f1` | `3.0539` | `0.8947` | `0.8500` | **`0.8718`** | **`0.1000`** | `0.1500` | `17 / 18 / 2 / 3` |
| `recall_at_min` | `2.7203` | `0.5758` | **`0.9500`** | `0.7170` | `0.7000` | **`0.0500`** | `19 / 6 / 14 / 1` |
| `precision_at_min` | `3.3223` | **`1.0000`** | `0.7000` | `0.8235` | **`0.0000`** | `0.3000` | `14 / 20 / 0 / 6` |

- `youden` and `f1` converge on the optimal balanced point (`thr=3.0539`, `F1=0.8718`, `FPR=0.1000`).
- `precision_at_min` eliminates false alarms (`FPR=0.0000`) at the cost of `6` missed defects (`FNR=0.3000`).
- `recall_at_min` catches `19/20` defects (`FNR=0.0500`) at the cost of `14/20` false alarms (`FPR=0.7000`).

---

## 2. Spatial Smoothing Sigma Ablation (`visa_pcb2` `val`, 20 masks)

| Sigma | Mean Pixel AUROC | Mean Pixel AP | Mean AU-PRO |
|---|---:|---:|---:|
| `0.0` | `0.8292` | `0.0489` | `0.4978` |
| `4.0` | `0.8316` | `0.0504` | `0.5026` |
| `8.0` | `0.8369` | `0.0536` | `0.5079` |
| **`12.0`** | **`0.8438`** | **`0.0569`** | **`0.5167`** |

Monotonic validation improvement across all three continuous ranking/region metrics (`Pixel AUROC +0.0146`, `Pixel AP +0.0080`, `AU-PRO +0.0189` from `sigma=0.0` to `12.0`). Production defaults remain unchanged pending multi-category validation.

---

## 3. Uncertainty & Calibration Semantics

- `score_is_calibrated = false` denotes **uncalibrated raw distance scores** (not probabilities).
- Threshold calibration (`youden_j`, `recall_at_min`, `precision_at_min`) sets a decision boundary on validation data without converting anomaly scores into probabilities.
- `reliability_state = "uncertain"` with `anomaly_detected = true` intentionally separates the raw threshold crossing from the borderline/review-required operational state.
