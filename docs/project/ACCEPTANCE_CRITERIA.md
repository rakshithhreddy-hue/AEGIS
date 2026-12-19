# AEGIS — Acceptance Criteria

| Requirement | Acceptance Criteria |
|---|---|
| REQ-01 | Valid JPEG/PNG/BMP/TIFF/WebP decode cleanly; spoofed extensions, empty payloads, and undersized images return `IngestionError` / HTTP 400. |
| REQ-02 | Dark, flat, and blurry synthetic images fail the quality gate with explicit reasons and recommendations. |
| REQ-03 | Non-square images letterbox cleanly and `inverse_map_score_map` restores exact `(orig_height, orig_width)` with finite values. |
| REQ-04 | Feature extractor returns finite `(grid_h, grid_w, dim)` tensors deterministically. |
| REQ-05 | Untrained models raise `AnomalyModelError`; fitted `padim_lite` and `patchcore_lite` score synthetic defects strictly above normal references. |
| REQ-06 | Spatial evidence produces aligned RGB heatmap, overlay, binary mask, and ≥1 connected region on synthetic defects. |
| REQ-07 | Quality failures trigger `abstained: true` and `review_required: true`; uncalibrated scores always set `score_is_calibrated: false`. |
| REQ-08 | Evaluation harness computes exact AUROC, AP, Precision, Recall, F1, FPR, FNR, and latency; threshold calibration uses validation split only. |
| REQ-09 | Dataset manifest builder hashes files, records splits, detects duplicates and train/test hash leakage. |
| REQ-10 | Path traversal attempts (`..`) raise `ValueError`; all DB/artifact files stay inside `AEGIS_ROOT`. |
| REQ-11 | Frontend passes `tsc -b && vite build` with zero errors. |
| REQ-12 | `ruff check`, `pytest`, `LIVE_PROGRESS.md`, and clean Git commit pushed to `github.com/rakshithhreddy`. |
