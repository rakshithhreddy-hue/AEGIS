# AEGIS — Phase 12 Report: Decoupled Validation-Only Pixel Threshold Calibration (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `40` train normal, `20+20` val, `30+30` test, `50` pixel masks, `0` duplicates, `0` leakage)
- **Detector**: `patchcore_lite` | **Extractor**: `mobilenet_v3_small_v1` (CPU)
- **Config**: `512px / g32 / max_memory_patches=4096 / calibration=recall_at_min / --calibrate-pixel --pixel-candidates 32`
- **Artifacts**: `data/reports/phase12_pcb1_mnv3_512_g32_recall_b4096_pxcal.{json,csv}`

## Held-Out `test` Comparison (`n = 60`, `30` pixel masks)

| Metric | Phase 10B Baseline | Phase 12 (`--calibrate-pixel`) | Change |
|---|---|---|---|
| **Image AUROC** | `0.9978` | **`0.9978`** | Preserved |
| **Image AP** | `0.9978` | **`0.9978`** | Preserved |
| **Precision / Recall / F1** | `1.0000 / 0.6667 / 0.8000` | **`1.0000 / 0.6667 / 0.8000`** | Preserved |
| **FPR / FNR** | `0.0000 / 0.3333` | **`0.0000 / 0.3333`** | Preserved |
| **Pixel AUROC** | `0.9150` | **`0.9150`** | Preserved |
| **Pixel AP** | `0.1280` | **`0.1280`** | Preserved |
| **AU-PRO** | `0.6876` | **`0.6876`** | Preserved |
| **Mean Pixel IoU** | `0.0238` | **`0.0279`** | **`+0.0041` (`+17.2%`)** |
| **Mean Pixel Dice** | `0.0392` | **`0.0474`** | **`+0.0082` (`+20.9%`)** |
| **Image Threshold** | `11.0829` | `11.0829` | Unchanged |
| **Pixel Threshold** | `11.0829` (coupled) | **`10.8413`** (decoupled, `val`-only) | `-0.2416` |
| **Mean Latency (test)** | `108.42 ms` | `90.27 ms` | `-18.15 ms` |

## Validation Calibration Summary (`val`, `20` pixel masks)
- Image calibration (`recall_at_min`, target `0.95`): threshold `11.0829`, val P/R/F1 `0.95 / 0.95 / 0.95`, FPR/FNR `0.05 / 0.05`.
- Pixel calibration (`pixel_dice_max`, `32` candidates): threshold `10.8413`, val Dice `0.1301`, val IoU `0.0696` (`calibrated_on_validation: true`).
- `test` calibration dicts are strictly empty (`{}`).

## Verification
- `scripts/verify_all.ps1`: **EXIT 0** — Ruff `All checks passed!`, Pytest **`36 passed, 1 warning`** (`59.48s`), Frontend `tsc -b && vite build` **`1.24s`**.
