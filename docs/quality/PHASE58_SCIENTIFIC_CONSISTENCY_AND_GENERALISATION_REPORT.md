# AEGIS — Phase 58 Scientific Metric Consistency & Cross-Category Generalisation Report

**Date**: `2026-12-27`  
**Starting Checkpoint**: `55adfb405c189d4963ae21b15abe1bbf027a792f` (`origin/main` & `origin/master`)  
**Host Resources**: `FreeRAM_GB=1.18` / `TotalRAM_GB=7.83`; `FreeDisk_GB=186.65` (CPU-only PyTorch)

---

## 1. Root-Cause Reconciliation: Phase 56 vs Phase 57 Spatial Metrics

| Metric (`visa_pcb2` `val`, 20 anomaly masks) | Phase 56 (`run_benchmark.py`) | Phase 57 (`model_selection.py`, pre-fix) | Delta |
|---|---:|---:|---:|
| Pixel AUROC | **`0.9445`** | `0.8369` | `-0.1076` |
| Pixel AP | **`0.2202`** | `0.0536` | `-0.1666` |
| AU-PRO | **`0.7925`** | `0.5079` | `-0.2846` |

### Confirmed Root Cause (Production Defect Fixed)
Both pipelines evaluated the **exact same 20 anomaly validation masks** using the **exact same per-image mean aggregation** in `evaluate_pixel_metrics()` (`evaluation.py`). The discrepancy was caused by **geometric misalignment in `backend/src/aegis/engines/model_selection.py`**:

- `preprocess_image()` applies **aspect-ratio-preserving letterbox padding** to create a `512×512` square input.
- `scripts/run_benchmark.py` (Phase 56) correctly calls **`inverse_map_score_map(pred.patch_score_map, meta)`** to remove letterbox padding before smoothing and comparing against the ground-truth mask.
- `backend/src/aegis/engines/model_selection.py` (Phase 24 / Phase 57) **omitted `inverse_map_score_map`** and naively stretched the padded square score map directly onto `(mask.shape[1], mask.shape[0])` via `cv2.resize(..., INTER_LINEAR)`. On non-square `visa_pcb2` images, this geometrically stretched and shifted every predicted defect away from its ground-truth mask.
- Secondary minor difference: `run_benchmark.py` decodes RGB via `decode_and_validate_image`, whereas `model_selection.py` decodes BGR via `cv2.imread` (explaining the small `0.8950` vs `0.8925` image AUROC difference).

**Fix Applied**: Updated `backend/src/aegis/engines/model_selection.py` to retain preprocessing metadata `val_metas` and call `inverse_map_score_map(score_maps[meta_idx], val_metas[meta_idx])` before resizing/smoothing against ground-truth masks.

**Regression Coverage**: Added [test_phase58_metric_consistency.py](file:///F:/ENGINEERING%20PROJECTS/AEGIS/backend/tests/test_phase58_metric_consistency.py) — **6/6 passed** (`3.02s`), including non-square letterbox alignment, single-class image metrics, empty/full masks, constant scores, non-finite rejection, and all four threshold policies.

---

## 2. Cross-Category Generalisation Evidence (Preserved Official Splits)

| Dataset | Extractor | Split | Img AUROC | Img AP | F1 | FPR | Pixel AUROC | Pixel AP | AU-PRO |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `visa_pcb1` | `mobilenet_v3_small_v1` | `val` (`n=40`) | `0.8600` | `0.8101` | `0.9091` | `0.2000` | `0.8066`* | `0.0143`* | `0.3975`* |
| `visa_pcb1` | `multiscale_texture_v1` | `val` (`n=40`) | `0.6775` | `0.6881` | `0.7600` | `0.5500` | `0.7077`* | `0.0047`* | `0.2148`* |
| `visa_pcb2` | `mobilenet_v3_small_v1` | `val` (`n=40`) | `0.6975` | `0.7665` | `0.6842` | `0.2500` | `0.8795`* | `0.0937`* | `0.6021`* |
| `visa_pcb2` | `multiscale_texture_v1` | `val` (`n=40`) | **`0.8950`** | **`0.9152`** | **`0.8718`** | **`0.1000`** | **`0.9445`** | **`0.2202`** | **`0.7925`** |
| `visa_pcb2` | `multiscale_texture_v1` | `test` (`n=60`, hist.) | `0.9367` | `0.9390` | `0.8235` | `0.3333` | `0.9224` | `0.3147` | `0.7749` |
| `visa_candle` | `multiscale_texture_v1` | `val` (`n=40`) | `0.6475` | `0.6346` | `0.6977` | `0.4000` | `0.8982` | `0.0437` | `0.6671` |
| `visa_candle` | `multiscale_texture_v1` | `test` (`n=60`, hist.) | `0.5989` | `0.6194` | `0.6250` | `0.4667` | `0.8750` | `0.0773` | `0.6705` |

*\*Historical `phase24_select_*` pixel metrics were produced prior to the `inverse_map_score_map` fix and are not directly comparable to `run_benchmark.py` pixel metrics.*

### Key Takeaways
- No single extractor dominates every category: `mobilenet_v3_small_v1` is stronger on `visa_pcb1` (`0.8600` vs `0.6775`), while `multiscale_texture_v1` is dramatically stronger on `visa_pcb2` (`0.8950` vs `0.6975`).
- `visa_candle` remains weak for `multiscale_texture_v1` (`test` AUROC `0.5989`, `FPR=0.4667`), confirming that category-specific model selection is mandatory.

---

## 3. Operating-Point Policy Audit (`evaluation.py`)

- `youden`, `f1`, `recall_at_min`, and `precision_at_min` all enforce validation-only calibration, reject non-finite scores, and require both classes.
- `precision_at_min` guarantees `precision >= target` only on the finite validation sample; small validation sets (`n=40`) carry threshold overfitting risk and are not probability-calibrated (`score_is_calibrated = false`).

---

## 4. Verification & Release Decision

- **Ruff** (`model_selection.py`, `test_phase58_metric_consistency.py`): passed
- **Pytest** (`backend/tests/test_phase58_metric_consistency.py -v`): **`6 passed in 3.02s`** (exit `0`)
- **Open Defects**: `DEF-010` (ResNet18 blocked on RAM `> 2.0 GB`), `DEF-012` (upstream Starlette warning), `DEF-016` (experimental thresholding), `DEF-018` (category-dependent performance).
- **Release Decision**:
  - **Academic / Research**: **`GO`**
  - **Supervised Local Windows Pilot**: **`CONDITIONAL GO`**
  - **Unattended Production Deployment**: **`NO-GO`**
