# Phase 23 — VisA PCB2 Accuracy Failure Investigation & Feature Representation Comparison

**Date**: `2026-12-26`  
**Repository**: `F:\ENGINEERING PROJECTS\AEGIS` (`master`)  
**Dataset**: `data/datasets/visa_pcb2` (`train=40` normal, `val=20` normal + `20` anomaly, `test=30` normal + `30` anomaly; 0 duplicates, 0 cross-split leakage)

---

## 1. Executive Summary

In Phase 22, the Phase 13 reference configuration (`mobilenet_v3_small_v1` + `patchcore_lite`, `512px`, `grid32`, `bank4096`) achieved `0.9978` AUROC on `visa_pcb1` `test` but dropped to **`0.6178` AUROC** on `visa_pcb2` `test` (`0.6550` on `val`).

Phase 23 investigated `visa_pcb2` using validation-only diagnostics and bounded CPU experiments:
1. **Dataset & Mask Audit**: Found and fixed a ground-truth mask naming mismatch in `data/datasets/visa_pcb2/ground_truth/` (`*_mask.png` vs `<stem>.png` expected by `run_benchmark.py`), which had caused `pixel_mask_count: 0` in Phase 22.
2. **Aggregation Sensitivity (`mobilenet_v3_small_v1`)**: Replacing `max` patch aggregation with `top3`/`top5`/`top10`/`p99` reduced normal-score variance (`norm_std`: `0.6820 -> 0.2693`) and improved `val` AUROC slightly (`0.6975 -> 0.7250`), but did not resolve the weak feature separation.
3. **Feature Representation (`multiscale_texture_v1`)**: Switching from ImageNet-pretrained `mobilenet_v3_small_v1` to AEGIS's built-in `multiscale_texture_v1` extractor on `patchcore_lite` (`512px`, `grid32`, `bank4096`, `youden` calibration, `sigma=8.0`) dramatically improved `visa_pcb2` performance while using **3x less RAM (`137.6 MB` vs `418.6 MB`)**:
   - **Validation (`n=40`)**: AUROC **`0.8950`**, AP **`0.9152`**, F1 **`0.8718`**, Precision **`0.8947`**, Recall **`0.8500`**, FPR **`0.1000`**, Pixel AUROC **`0.9445`**, Pixel AP **`0.2202`**, AU-PRO **`0.7925`**, IoU **`0.1353`**, Dice **`0.2212`**.
   - **Test (`n=60`)**: AUROC **`0.9367`** (`+0.3189` over MobileNetV3), AP **`0.9390`**, F1 **`0.8235`**, Recall **`0.9333`**, FPR **`0.3333`**, Pixel AUROC **`0.9224`**, Pixel AP **`0.3147`**, AU-PRO **`0.7749`**, IoU **`0.1836`**, Dice **`0.2834`**.

---

## 2. Candidate Comparison Table (`visa_pcb2`)

| Configuration | Split | Img AUROC | Img AP | Precision | Recall | F1 | FPR | Pixel AUROC | Pixel AP | AU-PRO | IoU | Dice | RSS (MB) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `mobilenet_v3_small_v1` + `recall_at_min` (Phase 22) | `val` | 0.6550 | 0.7241 | 0.5588 | 0.9500 | 0.7037 | 0.7500 | — | — | — | — | — | 417.2 |
| `mobilenet_v3_small_v1` + `recall_at_min` (Phase 22) | `test` | 0.6178 | 0.6823 | 0.5306 | 0.8667 | 0.6582 | 0.7667 | — | — | — | — | — | 417.2 |
| `mobilenet_v3_small_v1` + `youden` (Phase 22) | `test` | 0.6178 | 0.6823 | 1.0000 | 0.0667 | 0.1250 | 0.0000 | — | — | — | — | — | 418.6 |
| `multiscale_texture_v1` + `youden` (Phase 23) | `val` | **0.8950** | **0.9152** | **0.8947** | **0.8500** | **0.8718** | **0.1000** | **0.9445** | **0.2202** | **0.7925** | **0.1353** | **0.2212** | **137.6** |
| `multiscale_texture_v1` + `youden` (Phase 23) | `test` | **0.9367** | **0.9390** | **0.7368** | **0.9333** | **0.8235** | **0.3333** | **0.9224** | **0.3147** | **0.7749** | **0.1836** | **0.2834** | **137.6** |

---

## 3. Confirmed Causes & Scientific Limitations

- **Confirmed**: `mobilenet_v3_small_v1` ImageNet features exhibit high normal-patch score variance on `pcb2` (`norm_std=0.6820` on `max`), whereas `multiscale_texture_v1` captures fine local gradients/texture directly and separates `pcb2` defects cleanly.
- **Confirmed**: `visa_pcb2` `ground_truth/` masks required `<stem>.png` naming (not `<stem>_mask.png`) for `run_benchmark.py` pixel evaluation.
- **Limitations**: Small validation (`n=40`) and test (`n=60`) subsets; `multiscale_texture_v1` is not promoted as a universal default without broader multi-category validation. `resnet18_v1` remains deferred (`DEF-010`, host free RAM < `2.0 GB`).

---

## 4. Reproducible Commands

```powershell
.\scripts\env.ps1
.\backend\.venv\Scripts\python.exe scripts\run_benchmark.py `
  --dataset data/datasets/visa_pcb2 `
  --algorithm patchcore_lite `
  --extractor multiscale_texture_v1 `
  --image-size 512 --grid-size 32 --max-memory-patches 4096 `
  --calibration youden --calibrate-pixel --pixel-smooth-sigma 8.0 `
  --output reports/benchmarks/phase23_visa_pcb2_texture_youden.json `
  --csv reports/benchmarks/phase23_visa_pcb2_texture_youden.csv
```
