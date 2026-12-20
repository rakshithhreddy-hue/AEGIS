# AEGIS — Current Phase

- **Phase**: Phase 4 — Pixel Metrics, Tiling, Evidence Exports, Model Integrity Verify & Ops Automation
- **Previous Verified Commit**: `04472f2`
- **Timestamp**: `2026-12-20T12:06+05:30`
- **Expanded Industrial Requirement Inventory**: **19 / 24 verified (79.2%)** (historical 11/13 = 84.6% preserved)
- **Host Resources**: `7.83 GB RAM total`, **`1.10 GB free`**, `180.91 GB free` on `F:`

## Completed in Phase 4
- Added `evaluate_pixel_metrics()` (pixel AUROC, IoU, Dice, precision, recall) and `threshold_sweep()` in `backend/src/aegis/engines/evaluation.py`.
- Added overlap-aware `tile_image()` and Hann-weighted `stitch_tile_scores()` in `backend/src/aegis/engines/preprocessing.py`.
- Added `verify_model_integrity()` + `GET /api/v1/models/{model_id}/verify` (verifies artifact presence & SHA-256 without deserializing untrusted pickle) + `Verify` button in Models tab.
- Added `GET /api/v1/inspections/{id}/export/csv` (detected regions CSV) and `GET /api/v1/inspections/{id}/export/bundle` (ZIP evidence package with `original`, `heatmap`, `overlay`, `mask`, `report.json`, `regions.csv`) + buttons in Inspect tab.
- Added unified Windows automation scripts: `scripts/verify_all.ps1`, `scripts/backup.ps1`, `scripts/restore.ps1` (drill verified with SHA-256 into `.cache/restore_staging`).
- Added `backend/tests/test_advanced_capabilities.py`.

## Remaining Open Gates
1. `AEGIS-REQ-07`: `resnet18_v1` weights deferred (only `1.10 GB` free RAM; `mobilenet_v3_small_v1` is cached & verified at `9.83 MB`).
2. `AEGIS-REQ-13`: `data/datasets/` awaits a real permitted industrial dataset subset (e.g., VisA or MVTec AD).
3. `AEGIS-REQ-14` / `AEGIS-REQ-15`: Logical/structural and open-world zero-shot anomaly research (deferred post-dataset).
4. `AEGIS-REQ-23`: Clean-room fresh install drill.
