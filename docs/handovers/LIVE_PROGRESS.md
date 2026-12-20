# AEGIS — Live Progress Tracker

- **Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
- **Last Checkpoint**: `2026-12-20T19:26+05:30`
- **Current Phase**: Phase 9 — Real Industrial Benchmark Complete (VisA PCB1, CC BY 4.0)
- **Full Industrial Requirement Inventory**: **21 / 24 (87.5%) verified**, **2 EXPERIMENTAL** (`AEGIS-REQ-14`, `AEGIS-REQ-15`), **1 PARTIALLY VERIFIED** (`AEGIS-REQ-07` ResNet18 deferred on `<2 GB` RAM hosts)
- **Critical / High Open Defects**: `0`

## Verified Command & Benchmark Results
- **Archive**: `data/datasets/VisA_20220922.tar` (`1,929,840,640 bytes`, SHA-256 `2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362`), `LICENSE-DATASET` verified **CC BY 4.0**.
- **Extraction**: `data/datasets/visa_pcb1_raw/` (`1,207` files, `297,668,810 bytes`); subset `data/datasets/visa_pcb1/` (`40` train normal, `20+20` val, `30+30` test, `50` binary masks, `0` missing/corrupt/duplicates/leakage).
- **Real Held-Out `test` (`n=60`, `30` pixel masks)**:
  - `multiscale_texture_v1` + `patchcore_lite`: Image AUROC `0.6833`, AP `0.7297`, F1 `0.6479`, Pixel AUROC `0.8923`, Pixel AP `0.2072`, AU-PRO `0.6305`, latency `69.26 ms`, RSS `139.6 MB`.
  - `mobilenet_v3_small_v1` + `patchcore_lite`: **Image AUROC `1.0000`, AP `1.0000`, Precision `1.0000`, Recall `0.7667`, F1 `0.8679`, FPR `0.0000`**, Pixel AUROC `0.8792`, Pixel AP `0.1241`, AU-PRO `0.5839`, latency **`25.30 ms`**, RSS `402.5 MB`.
- **Experimental (`scripts/run_visa_experimental.py`)**:
  - `StructuralLayoutChecker`: flagged `75%` of normal vs `100%` of anomaly PCB1 images (high false positive rate — clearly stays EXPERIMENTAL).
  - `LightweightNoveltyDetector`: `0%` novelty rate at threshold `2.0` (mean ratio `0.9172` normal vs `1.0688` anomaly — weak signal on subtle PCB1 defects with texture features).
- **`scripts/verify_all.ps1`**: **EXIT 0** — Ruff `All checks passed!`, Pytest **29 passed, 0 failed, 0 skipped, 1 warning** (18.12s), Frontend `tsc -b && vite build` passed in **925ms**.

## Next Recommended Tasks
1. Evaluate higher-resolution `512px` / `grid_size=32` / overlap-aware tiling on VisA PCB1 to improve pixel IoU/Dice (`0.02–0.15` currently).
2. Tune recall-focused validation threshold selection (in addition to Youden J) to reduce the 7 false negatives on held-out PCB1.
3. Verify `resnet18_v1` when free RAM exceeds `2.0 GB`.
