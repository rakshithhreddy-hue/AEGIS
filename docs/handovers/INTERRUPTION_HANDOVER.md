# AEGIS — Self-Contained Interruption Handover

**Last Updated**: `2026-12-21T09:57+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` (local commits only — **NOT pushed** to GitHub)

## Verified State
- **Phase 10B Complete**: Both sequential VisA PCB1 experiments finished cleanly and saved under `data/reports/`:
  - `phase10b_pcb1_mnv3_256_g16_recall_b2048_20261221_094840.{json,csv}`: Image AUROC **`1.0000`**, AP **`1.0000`**, P `1.0000`, R `0.6667`, F1 `0.8000`, FPR `0.0000`, Pixel AUROC `0.8792`, AU-PRO `0.5839`, latency `26.96 ms`, RSS `404.0 MB`.
  - `phase10b_pcb1_mnv3_512_g32_recall_b4096_20261221_094840.{json,csv}`: Image AUROC **`0.9978`**, AP **`0.9978`**, P `1.0000`, R `0.6667`, F1 `0.8000`, FPR `0.0000`, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, latency `108.42 ms`, RSS `419.6 MB`.
- **Report**: `docs/research/PHASE_10B_OPTIMISATION_REPORT.md`
- **Dataset**: `data/datasets/VisA_20220922.tar` (CC BY 4.0) preserved intact; leak-free `data/datasets/visa_pcb1/` unchanged.

## Exact Next Action (Phase 11)
Decouple pixel-level segmentation threshold from image-level decision threshold (calibrated on `val` masks only) to raise IoU/Dice, and compare against current `0.0238 / 0.0392` baseline.
