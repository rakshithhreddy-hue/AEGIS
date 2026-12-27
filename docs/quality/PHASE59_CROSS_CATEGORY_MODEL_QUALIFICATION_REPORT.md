# AEGIS — Phase 59 Cross-Category Model Qualification & Spatial Consistency Report

**Date**: `2026-12-27`  
**Starting Checkpoint**: `6df6f482e16694bcc50edbedd61aca828d91589c` (`origin/main` & `origin/master`)  
**Pipeline**: `scripts/select_extractor.py` using the Phase 58 fixed `inverse_map_score_map()` coordinate restoration in `backend/src/aegis/engines/model_selection.py`.  
**Data Governance**: **Validation-only** (`train=40` normal, `val=20` normal + `20` anomaly per category; policy=`balanced`, calibration=`youden`, `seed=42`, out-of-fold threshold evaluation). Historical `test` splits remained untouched.

---

## 1. Three-Category Qualification Summary (`git_revision: 6df6f48`)

| Dataset | Status | Recommended Extractor | Img AUROC | Img AP | Precision | Recall | F1 | FPR | Pixel AUROC | Pixel AP | AU-PRO | Mean Latency |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `visa_pcb1` | **`recommended`** | `mobilenet_v3_small_v1` | **`0.8600`** | `0.8101` | `0.8261` | `0.9500` | `0.8837` | `0.2000` | **`0.9434`** | `0.1045` | **`0.8049`** | `48.19 ms` |
| `visa_pcb1` | rejected (`auroc<0.70`, `fpr>0.35`) | `multiscale_texture_v1` | `0.6775` | `0.6881` | `0.6071` | `0.8500` | `0.7083` | `0.5500` | `0.9115` | `0.1436` | `0.7002` | `149.01 ms` |
| `visa_pcb2` | **`insufficient_performance`** | `null` (both `<0.75` OOF recall) | — | — | — | — | — | — | — | — | — | — |
| `visa_pcb2` | rejected (`auroc<0.70`, `recall<0.75`) | `mobilenet_v3_small_v1` | `0.6975` | `0.7665` | `0.7000` | `0.3500` | `0.4667` | `0.1500` | **`0.9502`** | `0.2157` | **`0.8077`** | `51.66 ms` |
| `visa_pcb2` | rejected (`recall<0.75`) | `multiscale_texture_v1` | **`0.8925`** | **`0.9272`** | `0.8750` | `0.7000` | `0.7778` | `0.1000` | `0.9331` | `0.1955` | `0.7543` | `151.87 ms` |
| `visa_candle` | **`recommended`** | `mobilenet_v3_small_v1` | **`0.9700`** | **`0.9725`** | **`0.8824`** | `0.7500` | **`0.8108`** | **`0.1000`** | **`0.9957`** | **`0.4804`** | **`0.9720`** | **`48.01 ms`** |
| `visa_candle` | rejected (`auroc<0.70`, `recall<0.75`) | `multiscale_texture_v1` | `0.6125` | `0.6250` | `0.5625` | `0.4500` | `0.5000` | `0.3500` | `0.9104` | `0.0468` | `0.6940` | `154.13 ms` |

---

## 2. Impact of Phase 58 `inverse_map_score_map()` Fix (Pre-Fix vs Post-Fix)

| Dataset | Extractor | Metric | Pre-Fix (Phase 24/57) | Post-Fix (Phase 59) | Gain |
|---|---|---|---:|---:|---:|
| `visa_pcb1` | `mobilenet_v3_small_v1` | AU-PRO | `0.3975` | **`0.8049`** | **`+0.4074`** |
| `visa_pcb1` | `multiscale_texture_v1` | AU-PRO | `0.2148` | **`0.7002`** | **`+0.4854`** |
| `visa_pcb2` | `mobilenet_v3_small_v1` | AU-PRO | `0.6021` | **`0.8077`** | **`+0.2056`** |
| `visa_pcb2` | `multiscale_texture_v1` | AU-PRO | `0.5079` | **`0.7543`** | **`+0.2464`** |

### Key Findings
1. **Breakthrough on `visa_candle`**: `visa_candle` was previously considered weak only because earlier benchmarks used `multiscale_texture_v1` (`AUROC=0.6125`). With `mobilenet_v3_small_v1`, `visa_candle` validation reaches **`0.9700` Image AUROC / `0.9957` Pixel AUROC / `0.9720` AU-PRO** at **`48.01 ms`**.
2. **Honest Qualification Gate**: On `visa_pcb2`, the engine honestly returned `insufficient_performance` (`recommended_extractor: null`) because out-of-fold validation recall (`0.7000` for `multiscale_texture_v1`, `0.3500` for `mobilenet_v3_small_v1`) fell below the `balanced` policy's `0.75` gate.
3. **No Universal Extractor**: `mobilenet_v3_small_v1` dominates `visa_pcb1` (`0.8600`) and `visa_candle` (`0.9700`), while `multiscale_texture_v1` has higher image AUROC on `visa_pcb2` (`0.8925` vs `0.6975`).

---

## 3. Verification & Release Decision

- **Ruff** (`test_phase59_spatial_parity.py`): `All checks passed!`
- **Pytest** (`test_phase58_metric_consistency.py`, `test_phase59_spatial_parity.py`): **`13 passed in 4.38s`** (exit `0`).
- **Artifacts**:
  - `reports/benchmarks/phase59_select_pcb1_balanced.json`
  - `reports/benchmarks/phase59_select_pcb2_balanced.json`
  - `reports/benchmarks/phase59_select_candle_balanced.json`
- **Release Decision**:
  - **Academic / Research**: **`GO`**
  - **Supervised Local Windows Pilot**: **`CONDITIONAL GO`**
  - **Unattended Production Deployment**: **`NO-GO`**
