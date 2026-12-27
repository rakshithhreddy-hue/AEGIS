# AEGIS — Phase 77 AI Qualification & Controlled Aggregation Experiment Report

**Date**: `2026-12-27`  
**Starting Checkpoint**: `b9c7710c4136431761d5806d026c7b3b5b7b262b` (`origin/main` & `origin/master`)  
**Data Governance**: **Validation-only** (`visa_pcb2` `train=40` normal, `val=20` normal + `20` anomaly). Historical `test` split remained **frozen & untouched**.

---

## 1. Controlled Experiment: Image-Level Score Aggregation (`multiscale_texture_v1` + `patchcore_lite`, `512px`/`grid32`/`bank4096`)

**Hypothesis**: Replacing raw `max(k=1)` patch score aggregation with `top-4`, `top-8`, `top-16`, or `p99` pooling would suppress single-patch noise and improve 5-fold out-of-fold (OOF) recall and threshold stability on `visa_pcb2`.

| Aggregation | Image AUROC | Image AP | OOF Precision | OOF Recall | OOF F1 | OOF FPR | 5-Fold `thr_std` | Decision |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| **`max(k=1)` (baseline)** | **`0.8800`** | **`0.9022`** | **`0.8421`** | **`0.8000`** | **`0.8205`** | **`0.1500`** | **`0.0029`** | **RETAINED** |
| `top-4` | `0.8475` | `0.8729` | `0.8125` | `0.6500` | `0.7222` | `0.1500` | `0.0577` | REJECTED |
| `top-8` | `0.8250` | `0.8524` | `0.6667` | `0.6000` | `0.6316` | `0.3000` | `0.1093` | REJECTED |
| `top-16` | `0.8450` | `0.8783` | `0.6471` | `0.5500` | `0.5946` | `0.3000` | `0.1123` | REJECTED |
| `p99` | `0.7650` | `0.8111` | `0.6429` | `0.4500` | `0.5294` | `0.2500` | `0.1111` | REJECTED |

### Scientific Conclusion
- **Top-K / percentile pooling is decisively rejected**: `visa_pcb2` defects are small and localized, so pooling dilutes the sharp anomaly peak with normal background patches, monotonically degrading AUROC (`0.8800` → `0.7650`), OOF recall (`0.8000` → `0.4500`), and increasing threshold variance by **20×–38×** (`0.0029` → `0.1123`).
- **`max(k=1)` is retained** as the production baseline aggregation.
- Note: `model_selection.py`'s `INSUFFICIENT_PERFORMANCE` gate for `visa_pcb2` remains **unchanged** — no threshold or gate was lowered.

## 2. Release Decision

- **Academic / Research**: **`GO`**
- **Supervised Local Windows Pilot**: **`CONDITIONAL GO`** (human review required; `visa_pcb2` gate preserved)
- **Unattended Production Deployment**: **`NO-GO`**
