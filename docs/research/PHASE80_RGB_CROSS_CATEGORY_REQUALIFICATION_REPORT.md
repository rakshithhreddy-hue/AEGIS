# AEGIS — Phase 80 Production RGB Cross-Category Requalification Report

**Date**: `2026-12-27`  
**Starting Checkpoint**: `c87bb584b21d92457eb98497e1220e927e31ac44` (`origin/main` & `origin/master`)  
**Pipeline**: Production `scripts/select_extractor.py` (`git_revision: c87bb58`, unified **RGB** decoding via `decode_and_validate_image`, Phase 58 `inverse_map_score_map()`, `balanced` policy: `min_auroc=0.70`, `min_recall=0.75`, `max_fpr=0.35`, `youden` 5-fold OOF `seed=42`).  
**Data Governance**: **Validation-only** (`train=40` normal, `val=20` normal + `20` anomaly per category). Historical `test` splits remained **frozen & untouched**.

---

## 1. Three-Category RGB Requalification Results (`git_revision: c87bb58`)

| Category | Status | Recommended Extractor | Img AUROC | Img AP | Precision | Recall | F1 | FPR | Pixel AUROC | Pixel AP | AU-PRO | Mean Latency |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`visa_pcb1`** | **`recommended`** | **`mobilenet_v3_small_v1`** | **`0.9325`** | `0.8880` | `0.9000` | `0.9000` | **`0.9000`** | **`0.1000`** | **`0.9471`** | `0.0764` | **`0.8175`** | `57.79 ms` |
| `visa_pcb1` | rejected (`fpr 0.4500 > 0.35`) | `multiscale_texture_v1` | `0.7250` | `0.7170` | `0.6538` | `0.8500` | `0.7391` | `0.4500` | `0.9113` | `0.1555` | `0.6987` | `159.70 ms` |
| **`visa_pcb2`** | **`recommended`** | **`multiscale_texture_v1`** | **`0.8800`** | `0.9022` | `0.8421` | `0.8000` | **`0.8205`** | **`0.1500`** | **`0.9445`** | `0.2202` | **`0.7925`** | `160.79 ms` |
| `visa_pcb2` | rejected (`auroc<0.70`, `recall<0.75`) | `mobilenet_v3_small_v1` | `0.6475` | `0.7196` | `1.0000` | `0.3000` | `0.4615` | `0.0000` | `0.9568` | `0.2121` | `0.8332` | `53.12 ms` |
| **`visa_candle`** | **`recommended`** | **`mobilenet_v3_small_v1`** | **`0.9500`** | `0.9475` | `0.8636` | **`0.9500`** | **`0.9048`** | **`0.1500`** | **`0.9957`** | `0.4637` | **`0.9695`** | `56.64 ms` |
| `visa_candle` | rejected (`auroc<0.70`, `recall<0.75`, `fpr>0.35`) | `multiscale_texture_v1` | `0.6250` | `0.6247` | `0.5714` | `0.6000` | `0.5854` | `0.4500` | `0.8982` | `0.0437` | `0.6671` | `158.82 ms` |

---

## 2. BGR (Phase 59) vs RGB (Phase 80) Impact Summary

| Category | Recommended Extractor | BGR Img AUROC | RGB Img AUROC | Delta | BGR OOF Recall | RGB OOF Recall | Gate Change |
|---|---|---:|---:|---:|---:|---:|---|
| `visa_pcb1` | `mobilenet_v3_small_v1` | `0.8600` | **`0.9325`** | **`+0.0725`** | `0.9500` | `0.9000` | PASS → **PASS** (`FPR 0.20→0.10`) |
| `visa_pcb2` | `multiscale_texture_v1` | `0.8925` | `0.8800` | `-0.0125` | `0.7000` | **`0.8000`** | FAIL → **PASS** (`thr_std 0.1567→0.0029`) |
| `visa_candle` | `mobilenet_v3_small_v1` | `0.9700` | `0.9500` | `-0.0200` | `0.7500` | **`0.9500`** | PASS → **PASS** (`F1 0.8108→0.9048`) |

### Artifacts
- `reports/benchmarks/phase80_rgb_select_pcb1_balanced.json`
- `reports/benchmarks/phase80_rgb_select_pcb2_balanced.json`
- `reports/benchmarks/phase80_rgb_select_candle_balanced.json`

## 3. Release Decision

- **Academic / Research**: **`GO`**
- **Supervised Local Windows Pilot**: **`CONDITIONAL GO`** (human review required; no auth/RBAC; validation selection does not replace independent held-out test qualification)
- **Unattended Production Deployment**: **`NO-GO`**
