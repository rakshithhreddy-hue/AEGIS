# AEGIS — Phase 17 Report: Validation of Experimental Structural & Novelty Engines (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `40` train normal, `20+20` val, `30+30` test, `0` duplicates, `0` leakage)
- **Scripts & Reports**:
  - `scripts/phase17_experimental_validation.py` → `data/reports/phase17_experimental_val.json` (`val`-only)
  - `scripts/phase17_novelty_heldout_check.py` → `data/reports/phase17_novelty_final_test.json` (single frozen `test` check)

## 1. `StructuralLayoutChecker` (`AEGIS-REQ-14`, `val`-only, `n=40`)
- **Config**: `min_area_ratio=0.005`, `max_centroid_shift=0.08`, `max_area_delta_ratio=0.25`, `fg_mode="auto"`, `512px`.
- **Fit**: `47.05 ms` (`expected_count=3`, `ref_total_area=0.10651`).
- **Latency**: **`1.223 ms`/image**.
- **Results**: `TP=20`, `TN=10`, `FP=10`, `FN=0` → **Recall `1.0000`**, **Precision `0.6667`**, **FPR `0.5000`**.
- **Violations**: `missing_component: 6`, `displaced_component: 11`, `extra_component: 13`.
- **Assessment**: Fast screening signal, but **remains `EXPERIMENTAL`** due to `50%` false-positive rate from global Otsu thresholding sensitivity on textured PCBs (`DEF-016`).

## 2. `LightweightNoveltyDetector` (`AEGIS-REQ-15`, MobileNetV3-Small `128-dim` global mean+std)
- **Fit**: `40` normal images, `baseline_nn_distance=0.3422`, RSS **`425.1 MB`**.
- **Validation Calibration (`val`, `n=40`)**: Youden J threshold **`1.2279`** (`AUROC=1.0000`, `AP=1.0000`, `P=1.0000`, `R=1.0000`, `F1=1.0000`, `FPR=0.0000`).

### Single Frozen Held-Out `test` Evaluation (`n=60`)
| Threshold | AUROC | AP | Precision | Recall | F1 | FPR | FNR | Mean Latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Default hardcoded `2.0` | `0.9511` | `0.9429` | `1.0000` | `0.0667` | `0.1250` | `0.0000` | **`0.9333`** | `34.68 ms` |
| **`val`-calibrated `1.2279`** | **`0.9511`** | **`0.9429`** | **`0.8824`** | **`1.0000`** | **`0.9375`** | `0.1333` | **`0.0000`** | **`34.68 ms`** |

- **Key Finding (`DEF-015`)**: The default hardcoded `novelty_ratio_threshold=2.0` misses **`93.3%`** of real VisA PCB1 anomalies (`F1=0.1250`). Calibrating strictly on `val` (`1.2279`) lifts held-out **`test` F1 to `0.9375`** with **`100%` recall (`30/30`)** in only **`34.68 ms`/image**, reusing existing MobileNetV3-Small weights with zero extra model downloads.
- **Note**: `LightweightNoveltyDetector` remains marked `EXPERIMENTAL` (not a replacement for Phase 13 PatchCore-Lite localisation, which provides spatial heatmaps and `0.9978` Image AUROC / `0.0000` FPR). It is an effective, lightweight complementary OOD/disagreement signal when validation-calibrated.

## 3. Verification
- `scripts/phase17_experimental_validation.py`: **EXIT 0**.
- `scripts/phase17_novelty_heldout_check.py`: **EXIT 0**.
- Full `scripts/verify_all.ps1` result recorded in `LIVE_PROGRESS.md`.
