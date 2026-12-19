# AEGIS — System Requirements

Authoritative requirement baseline mapped to the Master Directive.

- **REQ-01 (Mandatory)**: Safe static-image ingestion (JPEG/PNG/BMP/TIFF/WebP) with content verification, decompression-bomb protection, EXIF handling, SHA-256 hashing, and untouched originals.
- **REQ-02 (Mandatory)**: Objective image quality intelligence (blur, illumination, contrast, noise, clipping, resolution) with gating & recommendations.
- **REQ-03 (Mandatory)**: Configurable preprocessing with exact inverse coordinate mapping back to original image dimensions.
- **REQ-04 (Mandatory)**: Pluggable visual feature extraction with numerical validity checks (`multiscale_texture_v1` baseline + future CNN adapter).
- **REQ-05 (Mandatory)**: Genuine normal-reference anomaly detection (`padim_lite` & `patchcore_lite`) with untrained-model rejection.
- **REQ-06 (Mandatory)**: Spatial localisation (heatmap, overlay, binary mask, connected regions, bounding boxes, area ratio).
- **REQ-07 (Mandatory)**: Evidence provenance, uncalibrated-score disclosure, quality-gate abstention, and human-review flagging.
- **REQ-08 (Mandatory)**: Reproducible evaluation & benchmarking engine (Image AUROC, AP, Precision, Recall, F1, FPR, FNR, latency) and validation-based threshold calibration.
- **REQ-09 (Mandatory)**: Dataset manifest registration, SHA-256 integrity checks, split tracking, and duplicate/leakage detection.
- **REQ-10 (Mandatory)**: Local SQLite persistence with strict path confinement inside `F:\ENGINEERING PROJECTS\AEGIS`.
- **REQ-11 (Mandatory)**: Live React 19 + TypeScript + Vite frontend integrated with FastAPI backend.
- **REQ-12 (Mandatory)**: Continuous live progress tracking, checkpointing, and GitHub backup.
