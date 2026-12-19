# Section 08 — Product Requirements & Specification

## 1. Identity & Scope
- **Product**: AEGIS — Spatial Intelligence
- **Scope**: Software-only, local-first industrial static-image visual anomaly detection, localisation, quality gating, and evidence reporting.
- **Explicit Exclusions**: Video analysis, temporal anomaly detection, continuous surveillance, streaming pipelines, VIGIL features.

## 2. Target Users & Workflows
1. **Quality / Inspection Engineer**: Upload static images, verify image quality gates, run anomaly inspection against a trained reference model, inspect heatmaps/overlays/bounding boxes, review abstention/human-review flags, export JSON/evidence reports.
2. **ML / Research Engineer**: Create inspection profiles, upload normal-reference image sets, configure feature extractor & detector (PaDiM-lite / PatchCore-lite), fit & validate models, inspect thresholds, latency, and model metadata.

## 3. Requirements & Traceability

| ID | Classification | Requirement | Target Module | Verification |
|---|---|---|---|---|
| **REQ-01** | Mandatory | Safe static-image ingestion (JPEG/PNG/BMP/TIFF/WebP) verified by actual content magic/PIL decode, size/dimension/pixel limits, EXIF orientation, SHA-256 hash, duplicate detection, original preservation | `engines/ingestion.py` | Unit + security + edge-case tests |
| **REQ-02** | Mandatory | Image quality intelligence (blur, motion/defocus proxy, exposure/illumination, contrast, noise, resolution, saturation/clipping) with configurable rules, rejection reasons, and recommendations | `engines/quality.py` | Unit tests on controlled transforms |
| **REQ-03** | Mandatory | Configurable preprocessing with spatial correspondence metadata & inverse coordinate mapping back to original image dimensions | `engines/preprocessing.py` | Unit tests on coordinate mapping & aspect ratio |
| **REQ-04** | Mandatory | Modular visual feature extraction (multi-scale patch descriptors + optional PyTorch CNN extractor) with numerical validity checks & device fallback | `engines/features.py` | Unit tests on shapes, NaN/Inf guards, determinism |
| **REQ-05** | Mandatory | Genuine normal-reference anomaly detection (`padim_lite` & `patchcore_lite`) with real training/fitting, scoring, threshold management, and untrained-model rejection | `engines/anomaly.py` | Unit + integration tests on normal vs defective synthetic fixtures |
| **REQ-06** | Mandatory | Spatial intelligence & localisation (anomaly map, heatmap, overlay, thresholded mask, connected-region bboxes, area, relative area, pixel coords, region scores) | `engines/spatial.py` | Unit + alignment tests |
| **REQ-07** | Mandatory | Evidence & abstention policy: report quality warnings, model/config provenance, uncalibrated-score disclaimer, and flag human review when quality fails or score is borderline | `services/inspection.py` | Integration tests |
| **REQ-08** | Mandatory | Persistent local SQLite storage with safe path confinement inside `F:\ENGINEERING PROJECTS\AEGIS` | `db/models.py`, `core/paths.py` | Path traversal & DB integration tests |
| **REQ-09** | Mandatory | Interactive React + TypeScript + Vite inspection dashboard connected to live FastAPI backend | `frontend/` | Build + live API E2E check |
| **REQ-10** | Optional / Deferred | Anomalib / ONNX Runtime / WinCLIP zero-shot integration | Future adapter | Documented interface boundary |

## 4. Non-Functional Requirements
- **Hardware**: Reliable execution on Intel i7-10750H, ~8 GB RAM (low free headroom), optional GTX 1650 Max-Q 4 GB VRAM.
- **Security**: Strict path-traversal prevention, no arbitrary symlink escape outside `AEGIS_ROOT`, decompression-bomb limits, sanitized error messages, no fake scores.
- **Reliability**: Graceful error handling, CPU fallback, lazy model loading, bounded single-worker concurrency by default.
