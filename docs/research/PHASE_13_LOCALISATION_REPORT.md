# AEGIS — Phase 13 Report: Spatial Localisation Quality & Robustness Research (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `40` train normal, `20+20` val, `30+30` test, `50` pixel masks, `0` duplicates, `0` leakage)
- **Detector**: `patchcore_lite` | **Extractor**: `mobilenet_v3_small_v1` (CPU, `512px / g32 / bank=4096`)
- **Validation Diagnostic**: `data/reports/phase13_val_diagnostics.json` (`scripts/phase13_val_diagnostics.py`, **strictly `val`-only**)
- **Held-Out Benchmark Artifacts**: `data/reports/phase13_pcb1_mnv3_512_g32_recall_b4096_pxcal_sig8.{json,csv}`

## 1. Root-Cause Analysis: Why Pixel AP Remains Near `0.13`
1. **Extreme pixel class imbalance**: On `val` (`n=20` masks), defective pixels occupy only **`0.2129%`** of each image on average (`min 0.1014%`, `max 0.3768%`) — nearly a **500:1** background-to-defect ratio.
2. **Background tail overlap**: Although mean defect pixel score (`9.4708`) is strongly separated from mean background score (`5.1363`), the **background 99th percentile (`10.1081`) exceeds the mean defect score (`9.4708`)**. Because `1%` of background pixels is ~5× larger than the entire defect area, high-scoring normal component/edge patches dominate the top of the precision-recall curve.
3. **Coarse spatial grid vs tiny defects**: At `32×32` patch grid, a single patch covers `~0.10%` of the image — comparable to the smallest PCB1 defects (`0.1014%`).

## 2. Defect-Size Breakdown (`val` only, `n=20`)
| Size Bucket | Count | Pixel AUROC | Pixel AP | AU-PRO | IoU | Dice | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `tiny (<0.2%)` | `11` | `0.9293` | `0.0309` | `0.7643` | `0.0270` | `0.0500` | `0.0401` | `0.0731` |
| `small (0.2–1.0%)` | `9` | **`0.9656`** | **`0.1200`** | **`0.8739`** | **`0.0906`** | **`0.1582`** | **`0.1547`** | **`0.1860`** |

## 3. Validation-Only Gaussian Smoothing Sweep (`val`, `n=20`)
| `sigma` | `val` Pixel Thr | Pixel AUROC | Pixel AP | AU-PRO | IoU | Dice |
|---:|---:|---:|---:|---:|---:|---:|
| `0.0` | `10.8413` | `0.9456` | `0.0710` | `0.8136` | `0.0556` | `0.0987` |
| `2.0` | `10.7599` | `0.9457` | `0.0715` | `0.8137` | `0.0569` | `0.1008` |
| `4.0` | `10.6050` | `0.9461` | `0.0727` | `0.8142` | `0.0582` | **`0.1029`** |
| `6.0` | `10.7958` | `0.9465` | `0.0744` | `0.8159` | `0.0569` | `0.1003` |
| **`8.0`** | `10.6235` | **`0.9471`** | **`0.0764`** | **`0.8175`** | **`0.0583`** | `0.1027` |

## 4. Untouched Held-Out `test` Evaluation (`n = 60`, `30` pixel masks)
| Metric | Phase 12 Baseline (`sigma=0.0`) | Phase 13 (`sigma=8.0`) | Change |
|---|---:|---:|---|
| **Image AUROC / AP** | `0.9978 / 0.9978` | **`0.9978 / 0.9978`** | Preserved |
| **Precision / Recall / F1** | `1.0000 / 0.6667 / 0.8000` | **`1.0000 / 0.6667 / 0.8000`** | Preserved |
| **FPR / FNR** | `0.0000 / 0.3333` | **`0.0000 / 0.3333`** | Preserved |
| **Pixel AUROC** | `0.9150` | **`0.9160`** | **`+0.0010`** |
| **Pixel AP** | `0.1280` | **`0.1328`** | **`+0.0048` (+3.75%)** |
| **AU-PRO** | `0.6876` | **`0.6903`** | **`+0.0027`** |
| **Mean Pixel IoU** | `0.0279` | **`0.0279`** | Preserved |
| **Mean Pixel Dice** | `0.0474` | **`0.0475`** | **`+0.0001`** |
| **Process RSS** | — | `420.8 MB` | Bounded |
| **Mean Latency (test)** | `90.27 ms` | `105.57 ms` | `+15.30 ms` |

## 5. Verification
- `scripts/verify_all.ps1`: **EXIT 0** — Ruff `All checks passed!`, Pytest **`37 passed, 1 warning`** (`47.71s`), Frontend `tsc -b && vite build` **`2.96s`**.
- `test` calibration dicts remain strictly empty (`{}`).
