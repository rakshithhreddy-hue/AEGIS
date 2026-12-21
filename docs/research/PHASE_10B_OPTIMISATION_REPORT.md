# AEGIS — Phase 10B Optimisation Report: Memory-Bank Scaling & Recall Calibration (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `40` train normal, `20+20` val, `30+30` test, `50` pixel masks)
- **Detector**: `patchcore_lite` | **Extractor**: `mobilenet_v3_small_v1` (CPU, `9.83 MB` cached weights)

## Complete Held-Out `test` Comparison (`n = 60`, `30` pixel masks)

| Config | Bank | Image AUROC | Image AP | P / R / F1 | FPR / FNR | Pixel AUROC | Pixel AP | AU-PRO | IoU / Dice | Latency | RSS |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `256px / g16 / youden` *(Phase 9)* | `2048` | **`1.0000`** | **`1.0000`** | `1.00 / 0.77 / 0.87` | **`0.00`** / `0.23` | `0.8792` | `0.1241` | `0.5839` | **`0.0247 / 0.0411`** | **`25.3 ms`** | **`402.5 MB`** |
| `256px / g16 / recall(0.95)` *(Phase 10B)* | `2048` | **`1.0000`** | **`1.0000`** | `1.00 / 0.67 / 0.80` | **`0.00`** / `0.33` | `0.8792` | `0.1241` | `0.5839` | `0.0167 / 0.0281` | `27.0 ms` | `404.0 MB` |
| `512px / g32 / youden` *(Phase 10)* | `2048` | `0.9522` | `0.9303` | `0.95 / 0.63 / 0.76` | `0.03` / `0.37` | `0.9035` | `0.1009` | `0.6518` | `0.0099 / 0.0166` | `63.5 ms` | `419.1 MB` |
| `512px / g32 / recall(0.95)` *(Phase 10)* | `2048` | `0.9522` | `0.9303` | `0.90` / **`0.90`** / **`0.90`** | `0.10` / **`0.10`** | `0.9035` | `0.1009` | `0.6518` | `0.0153 / 0.0257` | `62.3 ms` | `419.7 MB` |
| **`512px / g32 / recall(0.95)` *(Phase 10B)*** | **`4096`** | **`0.9978`** | **`0.9978`** | `1.00 / 0.67 / 0.80` | **`0.00`** / `0.33` | **`0.9150`** | **`0.1280`** | **`0.6876`** | `0.0238 / 0.0392` | `108.4 ms` | `419.6 MB` |

## Root-Cause Finding: Why `512px / g32` Dropped Image AUROC in Phase 10
- Hypothesis confirmed: With `40` normal images at `g32` (`40 × 1024 = 40,960` patches), a fixed `2048`-patch memory bank retained only **5%** of normal patches (vs **20%** at `g16`).
- Doubling `max_memory_patches` from `2048 → 4096` (10% coverage) lifted **`512px / g32` held-out Image AUROC from `0.9522 → 0.9978`**, **Image AP from `0.9303 → 0.9978`**, **Pixel AUROC to `0.9150`**, **Pixel AP to `0.1280`**, and **AU-PRO to `0.6876`** — with **zero meaningful RAM penalty** (`419.6 MB` RSS vs `419.7 MB`).
- Trade-off: CPU latency rose from `62.3 ms → 108.4 ms` per image.

## Reproducibility
```powershell
.\backend\.venv\Scripts\python.exe scripts\run_benchmark.py `
  --dataset data\datasets\visa_pcb1 --algorithm patchcore_lite `
  --extractor mobilenet_v3_small_v1 --image-size 512 --grid-size 32 `
  --max-memory-patches 4096 --calibration recall_at_min `
  --output data\reports\phase10b_pcb1_mnv3_512_g32_recall_b4096.json `
  --csv data\reports\phase10b_pcb1_mnv3_512_g32_recall_b4096.csv
```
