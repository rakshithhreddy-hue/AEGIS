# AEGIS — Account Transfer Handover

- **Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
- **Branch**: `master` (ahead of `origin/master`; **not pushed**)
- **Date**: `2026-12-20`
- **Requirement Inventory**: Historical `11/13 (84.6%)`; full 24-requirement baseline at **19/24 (79.2%) verified**.
- **Single Verification Command**: `& "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"`
- **Backup/Restore**: Verified non-destructive drill (`backup.ps1` -> SHA-256 -> `restore.ps1` to `.cache/restore_staging`).
- **Cached Neural Model**: `mobilenet_v3_small-047dcff4.pth` (`9.83 MB`). `resnet18_v1` deferred (`1.10 GB` free RAM).
- **Datasets**: `data/datasets/` is empty; evaluation engine now supports both image-level (`AUROC`, `AP`, `P`, `R`, `F1`, `FPR`, `FNR`) and pixel-level (`pixel_auroc`, `IoU`, `Dice`) metrics ready for a real permitted dataset subset.
