# AEGIS — Live Progress Tracker

- **Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
- **Last Checkpoint**: `2026-12-21T09:57+05:30`
- **Current Phase**: Phase 10B — Memory-Bank Scaling & Recall Calibration Complete (VisA PCB1)
- **Full Industrial Requirement Inventory**: **21 / 24 (87.5%) verified**, **2 EXPERIMENTAL** (`AEGIS-REQ-14`, `AEGIS-REQ-15`), **1 PARTIALLY VERIFIED** (`AEGIS-REQ-07` ResNet18 deferred on `<2 GB` RAM hosts)
- **Critical / High Open Defects**: `0`

## Verified Phase 10B Benchmark Results (`visa_pcb1`, held-out `test`, `n=60`, `30` pixel masks)
- `256px / g16 / recall_at_min(0.95) / bank=2048` (`phase10b_pcb1_mnv3_256_g16_recall_b2048_20261221_094840.json`):
  - Image AUROC **`1.0000`**, AP **`1.0000`**, P **`1.0000`**, R `0.6667`, F1 `0.8000`, FPR **`0.0000`**, FNR `0.3333`
  - Pixel AUROC `0.8792`, Pixel AP `0.1241`, AU-PRO `0.5839`, IoU `0.0167`, Dice `0.0281`, latency **`26.96 ms`**, RSS `404.0 MB`
- `512px / g32 / recall_at_min(0.95) / bank=4096` (`phase10b_pcb1_mnv3_512_g32_recall_b4096_20261221_094840.json`):
  - Image AUROC **`0.9978`**, AP **`0.9978`**, P **`1.0000`**, R `0.6667`, F1 `0.8000`, FPR **`0.0000`**, FNR `0.3333`
  - Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, IoU `0.0238`, Dice `0.0392`, latency `108.42 ms`, RSS `419.6 MB`
- Root cause confirmed: doubling `max_memory_patches` from `2048 → 4096` at `512px / g32` restored held-out Image AUROC (`0.9522 → 0.9978`) and raised Pixel AUROC (`0.9035 → 0.9150`) and AU-PRO (`0.6518 → 0.6876`) with virtually zero extra RSS (`419.6 MB` vs `419.7 MB`).

## Next Recommended Tasks (Phase 11)
1. Evaluate pixel-level threshold calibration (e.g., validation-set pixel F1 / quantile threshold decoupled from image-level threshold) to improve IoU/Dice (`0.02–0.04`).
2. Benchmark `bank=4096` with `youden` or `f1` calibration on `512px / g32` once free RAM is comfortable (`>1.0 GB`).
3. Verify `resnet18_v1` only when free RAM exceeds `2.0 GB`.
