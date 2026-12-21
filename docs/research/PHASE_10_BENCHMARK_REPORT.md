# AEGIS — Phase 10 Benchmark Report: High-Resolution & Recall Calibration (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `40` train normal, `20+20` val, `30+30` test, `50` pixel masks)
- **Detector**: `patchcore_lite` | **Extractor**: `mobilenet_v3_small_v1` (CPU, lazy-loaded, `9.83 MB` weights)

## Held-Out `test` Comparison (`n = 60`, `30` pixel masks)

| Config | Image AUROC | Image AP | Precision | Recall | F1 | FPR | FNR | Pixel AUROC | Pixel AP | AU-PRO | IoU / Dice | Latency | RSS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `256px / g16 / youden` *(Phase 9)* | **`1.0000`** | **`1.0000`** | **`1.0000`** | `0.7667` | `0.8679` | **`0.0000`** | `0.2333` | `0.8792` | **`0.1241`** | `0.5839` | **`0.0247 / 0.0411`** | **`25.3 ms`** | **`402.5 MB`** |
| `512px / g32 / youden` *(Phase 10)* | `0.9522` | `0.9303` | `0.9500` | `0.6333` | `0.7600` | `0.0333` | `0.3667` | **`0.9035`** | `0.1009` | **`0.6518`** | `0.0099 / 0.0166` | `63.5 ms` | `419.1 MB` |
| `512px / g32 / recall_at_min(0.95)` *(Phase 10)* | `0.9522` | `0.9303` | `0.9000` | **`0.9000`** | **`0.9000`** | `0.1000` | **`0.1000`** | **`0.9035`** | `0.1009` | **`0.6518`** | `0.0153 / 0.0257` | `62.3 ms` | `419.7 MB` |

## Validation (`val`, `n=40`) Summary
- `512px / g32`: `Pixel AUROC = 0.9436`, `AU-PRO = 0.8059` (vs `0.8782 / 0.5824` at `256px / g16`).
- `recall_at_min (target=0.95)` selected `threshold = 11.6216` strictly on `val` (`val_recall=0.95`, `val_fpr=0.35`).

## Honest Engineering Findings
1. **Higher resolution improved pixel localization**: `512px / g32` raised held-out `test` Pixel AUROC (`0.8792 → 0.9035`) and AU-PRO (`0.5839 → 0.6518`) for only `+17 MB` RAM.
2. **Image-level trade-off**: `256px / g16` kept better Image AUROC (`1.0000` vs `0.9522`) because the fixed `2048`-patch memory bank covers `4×` fewer patches per image at `g16` than `g32`.
3. **Recall-constrained calibration worked on held-out test**: `recall_at_min` lifted `test` Recall from `0.6333 → 0.9000` and F1 from `0.7600 → 0.9000` (`FNR: 0.3667 → 0.1000`).
4. **Next lever**: Test `256px / g16` with `recall_at_min`, and investigate increasing `patchcore_lite` memory bank cap for `512px / g32` within the host RAM budget.
