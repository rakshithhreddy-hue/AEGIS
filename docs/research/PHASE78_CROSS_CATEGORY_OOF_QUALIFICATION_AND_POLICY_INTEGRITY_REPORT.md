# AEGIS — Phase 78 Cross-Category OOF Reproducibility & PCB2 Gate Reconciliation Report

**Date**: `2026-12-27`  
**Starting Checkpoint**: `d80bf8bd4d836664f7a96cd81f39bc10d7574f84` (`origin/main` & `origin/master`)  
**Host Resources**: `FreeRAM_GB=1.49` / `TotalRAM_GB=7.83` (Browser E2E & ResNet18 remain **`BLOCKED`** below safe RAM headroom)  
**Data Governance**: **Validation-only** (`visa_pcb2` `train=40` normal, `val=20` normal + `20` anomaly). Historical `test` split remained **frozen & untouched**.

---

## 1. Exact Root Cause of the `visa_pcb2` Gate Discrepancy (Resolved)

Both `model_selection.py` (Phase 59) and the Phase 77 script evaluated the same `balanced` policy (`min_auroc=0.70`, `min_recall=0.75`, `max_fpr=0.35`, `youden` threshold, `StratifiedKFold(n_splits=5, shuffle=True, random_state=42)`) on a **single fixed detector & memory bank** (so fold thresholds share an identical score scale).

The discrepancy was caused **100% by RGB vs BGR image decoding**:
- **`model_selection.py` (line 200)**: `cv2.imread(str(p), cv2.IMREAD_COLOR)` → **BGR**.
- **Phase 77 & production `services/inspection.py`**: `decode_and_validate_image(...)` → **RGB**.

## 2. Fold-by-Fold Reproduction (`visa_pcb2` `val`, `multiscale_texture_v1` + `patchcore_lite`, `512px`/`grid32`/`bank4096`)

### `MODE=RGB` (matches Phase 77 & production `inspection.py` to 4 decimals)
| Fold | `n_tr` / `n_te` | Threshold | TP/TN/FP/FN | P | R | F1 | FPR |
|---|---|---:|---|---:|---:|---:|---:|
| Fold 0 | `32 / 8` | `3.2795` | `3 / 3 / 1 / 1` | `0.7500` | `0.7500` | `0.7500` | `0.2500` |
| Fold 1 | `32 / 8` | `3.2795` | `3 / 3 / 1 / 1` | `0.7500` | `0.7500` | `0.7500` | `0.2500` |
| Fold 2 | `32 / 8` | `3.2795` | `3 / 4 / 0 / 1` | `1.0000` | `0.7500` | `0.8571` | `0.0000` |
| Fold 3 | `32 / 8` | `3.2795` | `4 / 4 / 0 / 0` | `1.0000` | `1.0000` | `1.0000` | `0.0000` |
| Fold 4 | `32 / 8` | `3.2868` | `3 / 3 / 1 / 1` | `0.7500` | `0.7500` | `0.7500` | `0.2500` |
| **POOLED** | `40` OOF | `3.2809` (`std=0.0029`, `range=0.0073`) | `16 / 17 / 3 / 4` | **`0.8421`** | **`0.8000`** | **`0.8205`** | **`0.1500`** |
| **MACRO** | `5` folds | — | — | — | `0.8000` (`std=0.1000`) | `0.8214` | `0.1500` |

- `AUROC=0.8800`, `AP=0.9022`, `score_min=2.5042`, `score_max=22.8694` → **`GATE(balanced): PASS`**.

### `MODE=BGR` (matches Phase 59 `model_selection.py` to 4 decimals)
| Fold | `n_tr` / `n_te` | Threshold | TP/TN/FP/FN | P | R | F1 | FPR |
|---|---|---:|---|---:|---:|---:|---:|
| Fold 0 | `32 / 8` | `3.0539` | `3 / 4 / 0 / 1` | `1.0000` | `0.7500` | `0.8571` | `0.0000` |
| Fold 1 | `32 / 8` | `3.0539` | `3 / 2 / 2 / 1` | `0.6000` | `0.7500` | `0.6667` | `0.5000` |
| Fold 2 | `32 / 8` | `3.0539` | `4 / 4 / 0 / 0` | `1.0000` | `1.0000` | `1.0000` | `0.0000` |
| Fold 3 | `32 / 8` | `3.0539` | `3 / 4 / 0 / 1` | `1.0000` | `0.7500` | `0.8571` | `0.0000` |
| Fold 4 | `32 / 8` | `3.4456` | `1 / 4 / 0 / 3` | `1.0000` | `0.2500` | `0.4000` | `0.0000` |
| **POOLED** | `40` OOF | `3.1323` (`std=0.1567`, `range=0.3916`) | `14 / 18 / 2 / 6` | `0.8750` | **`0.7000`** | `0.7778` | `0.1000` |
| **MACRO** | `5` folds | — | — | — | `0.7000` (`std=0.2449`) | `0.7562` | `0.1000` |

- `AUROC=0.8925`, `AP=0.9272`, `score_min=2.5323`, `score_max=23.5718` → **`GATE(balanced): FAIL`** (`recall 0.7000 < 0.75`).

### Threshold-Comparability & Policy Notes
- Because the detector is fitted **once** on `train/normal` and held fixed across all 5 validation folds, the `thr_std` values (`0.0029` RGB vs `0.1567` BGR) are on a genuinely comparable score scale.
- Conservative status retained: `visa_pcb2` remains `INSUFFICIENT_PERFORMANCE` in the production registry until `model_selection.py` is explicitly migrated to RGB decoding and re-verified across all categories.

## 3. Regression Tests & Release Decision

- Added [test_phase78_oof_policy_integrity.py](file:///F:/ENGINEERING%20PROJECTS/AEGIS/backend/tests/test_phase78_oof_policy_integrity.py) (`2` tests: strict OOF fold disjointness and Phase 59 vs Phase 77 `balanced` gate reconciliation).
- **Live SQLite**: `integrity_check = [('ok',)]`, `foreign_key_check = []`.
- **Academic / Research**: **`GO`**
- **Supervised Local Windows Pilot**: **`CONDITIONAL GO`** (no auth/RBAC; `visa_pcb2` gate preserved)
- **Unattended Production Deployment**: **`NO-GO`**
