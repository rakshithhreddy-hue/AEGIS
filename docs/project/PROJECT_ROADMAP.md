# AEGIS — Authoritative Project Roadmap

Restored against the Master Directive (`F:\ENGINEERING PROJECTS\AEGIS`).
Status taxonomy:
- **IMPLEMENTED AND VERIFIED**
- **IMPLEMENTED BUT NOT FULLY VERIFIED**
- **PARTIALLY IMPLEMENTED**
- **NOT IMPLEMENTED**
- **EXPERIMENTAL**
- **BLOCKED**
- **NOT APPLICABLE WITH JUSTIFICATION**

| Section | Area | Status | Notes / Evidence |
|---|---|---|---|
| 01–02 | Role, Identity & Static-Image Scope | IMPLEMENTED AND VERIFIED | Video/VIGIL explicitly excluded across docs & API. |
| 03 | Strict Filesystem & Storage Isolation | IMPLEMENTED AND VERIFIED | `core/paths.py`, `scripts/env.ps1`, `.cache/*` inside project root. |
| 04 | Hardware-Aware Engineering | IMPLEMENTED AND VERIFIED | Verified i7-10750H, 7.83 GB RAM (2.45 GB free), GTX 1650 Max-Q 4 GB VRAM; lazy single-model cache & CPU fallback. |
| 05 | Core Project Vision | IMPLEMENTED BUT NOT FULLY VERIFIED | Static-image anomaly scoring, localisation, quality gating, abstention; real-world dataset benchmarking pending. |
| 06 | Autonomous Execution Model | IMPLEMENTED AND VERIFIED | Checkpointed commits & live progress tracking. |
| 07 | Research & Competitive Intelligence | IMPLEMENTED AND VERIFIED | `docs/research/RESEARCH_REPORT.md` (PaDiM, PatchCore, EfficientAD, WinCLIP, competitors, licenses). |
| 08 | Product Requirements & Scope Control | IMPLEMENTED AND VERIFIED | `docs/project/SYSTEM_REQUIREMENTS.md`, `REQUIREMENT_TRACEABILITY.md`. |
| 09 | System Architecture | IMPLEMENTED AND VERIFIED | Modular monolith (`docs/architecture/ARCHITECTURE.md`). |
| 10 | Image Ingestion Engine | IMPLEMENTED AND VERIFIED | Content-verified decode, bomb limits, EXIF, SHA-256, duplicate check (`engines/ingestion.py`). |
| 11 | Image Quality Intelligence Engine | IMPLEMENTED AND VERIFIED | Blur, exposure, contrast, noise, clipping, gating (`engines/quality.py`). |
| 12 | Image Preprocessing Engine | IMPLEMENTED AND VERIFIED | Letterbox resize + exact inverse coordinate map (`engines/preprocessing.py`). |
| 13 | Visual Representation Engine | PARTIALLY IMPLEMENTED | `multiscale_texture_v1` verified; pluggable pretrained CNN (ResNet18/MobileNetV3) extractor not yet installed/enabled. |
| 14 | Anomaly Detection Engine | IMPLEMENTED AND VERIFIED | Genuine `padim_lite` & `patchcore_lite` with normal-reference fitting & untrained-model rejection. |
| 15 | Spatial Intelligence & Localisation | IMPLEMENTED AND VERIFIED | Heatmaps, overlays, masks, connected regions, bounding boxes (`engines/spatial.py`). |
| 16 | Open-World & Logical Anomaly Research | NOT IMPLEMENTED | Deferred to post-benchmark research phase. |
| 17+ | Evaluation, Benchmarking & Calibration | IN PROGRESS | Adding `engines/evaluation.py` (AUROC, AP, Precision, Recall, F1, FPR, FNR, latency) & validation threshold calibration. |
| 18+ | Dataset Management & Manifests | IN PROGRESS | Adding `engines/datasets.py` (manifest registration, SHA-256 integrity, split tracking, leakage check). |
| 47 | Live Progress & Interruption Recovery | IMPLEMENTED AND VERIFIED | `docs/handovers/LIVE_PROGRESS.md` & `NEW_ACCOUNT_STARTER_PROMPT.md`. |
