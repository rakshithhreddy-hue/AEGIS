# AEGIS — Final Model Performance Report

**Date**: `2026-12-26`

## Cross-Category Benchmark Summary

| Category | Extractor | Split | Img AUROC | Img AP | Precision | Recall | F1 | FPR | Pixel AUROC | Pixel AP | AU-PRO | IoU | Dice | RSS (MB) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `visa_pcb1` | `mobilenet_v3_small_v1` (P13 ref) | `test` | 0.9978 | 0.9978 | 1.0000 | 0.6667 | 0.8000 | 0.0000 | 0.9160 | 0.1328 | 0.6903 | 0.0279 | 0.0475 | 420.8 |
| `visa_pcb2` | `mobilenet_v3_small_v1` (P22) | `test` | 0.6178 | 0.6823 | 0.5306 | 0.8667 | 0.6582 | 0.7667 | — | — | — | — | — | 417.2 |
| `visa_pcb2` | `multiscale_texture_v1` (P23) | `val` | 0.8950 | 0.9152 | 0.8947 | 0.8500 | 0.8718 | 0.1000 | 0.9445 | 0.2202 | 0.7925 | 0.1353 | 0.2212 | 137.6 |
| `visa_pcb2` | `multiscale_texture_v1` (P23) | `test` | **0.9367** | **0.9390** | 0.7368 | **0.9333** | **0.8235** | 0.3333 | 0.9224 | **0.3147** | **0.7749** | **0.1836** | **0.2834** | **137.6** |
| `visa_candle` | `multiscale_texture_v1` (P24) | `val` | 0.6475 | 0.6346 | 0.6522 | 0.7500 | 0.6977 | 0.4000 | 0.8982 | 0.0437 | 0.6671 | 0.0201 | 0.0389 | 141.4 |
| `visa_candle` | `multiscale_texture_v1` (P24) | `test` | 0.5989 | 0.6194 | 0.5882 | 0.6667 | 0.6250 | 0.4667 | 0.8750 | 0.0773 | 0.6705 | 0.0141 | 0.0270 | 141.4 |

## Adaptive Selection Results (`select_extractor.py`, `val`-only, `balanced`)
- `visa_pcb1`: Recommended **`mobilenet_v3_small_v1`** (`AUROC=0.8600`, `F1=0.9091`, `Recall=1.0000`, `FPR=0.2000`); rejected `multiscale_texture_v1`.
- `visa_pcb2`: Recommended **`multiscale_texture_v1`** (`AUROC=0.8925`, `F1=0.8718`, `Recall=0.8500`, `FPR=0.1000`); rejected `mobilenet_v3_small_v1`.
