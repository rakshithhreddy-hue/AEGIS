# AEGIS — Spatial Intelligence

**Local-first, software-only, static-image industrial visual anomaly detection, spatial defect localisation, reliability evaluation, and evidence-backed inspection platform.**

> **Strict Scope**: Static images only. Video processing, VIGIL, physical hardware integration, and cloud microservices are explicitly excluded.

---

## Key Capabilities

- **Safe Static-Image Ingestion & Quality Gating**: Content-verified JPEG/PNG/BMP/TIFF/WebP ingestion, decompression-bomb guard, EXIF handling, SHA-256 hashing, and objective blur/illumination/contrast/clipping/noise gating with abstention.
- **Unsupervised Anomaly Detection**: `padim_lite` (regularized Mahalanobis Gaussian) and `patchcore_lite` (memory-bank k-NN with deterministic coreset subsampling).
- **Feature Extractors**: Handcrafted `multiscale_texture_v1` and CPU-safe lazy neural `mobilenet_v3_small_v1` (with `letterbox_v1` aspect-preserving preprocessing and exact inverse coordinate mapping).
- **Spatial Localisation**: Full-resolution Inferno heatmaps, bounding-box overlays, binary masks, connected-region analysis, and Hann-weighted overlap tiling.
- **Validation-Only Calibration**: `youden`, `f1`, `recall_at_min`, `precision_at_min`, and decoupled pixel calibration (`pixel_dice_max`) — never tuned on held-out `test` splits.
- **Reliability, Review & Exports**: Reliability states (`normal`, `anomalous`, `uncertain`, `unusable_image`), human review notes, bounded sequential batch runner, and JSON / Regions CSV / Evidence ZIP bundle exports.
- **Complementary Novelty Warning (Experimental)**: Compatibility-scoped `NoveltyCalibrationRecord` (SHA-256 fingerprint) surfacing domain-shift / model-disagreement warnings without altering primary PatchCore-Lite decisions.

---

## Visual Evidence (Live Playwright E2E)

### Defect Inspection & Spatial Localisation
![AEGIS Defect Inspection](docs/evidence/e2e/03_inspect_defect.png)

### Complementary Experimental Novelty & Disagreement Warning
![AEGIS Novelty Warning](docs/evidence/phase19_e2e/03_novelty_warning.png)

### Validation-Only Benchmarking
![AEGIS Benchmarks](docs/evidence/e2e/05_benchmarks.png)

### Batch Inspection & Dataset Management
| Batch Runner | Dataset Manifest & Integrity |
|---|---|
| ![AEGIS Batch](docs/evidence/e2e/06_batch.png) | ![AEGIS Datasets](docs/evidence/e2e/04_datasets.png) |

---

## Verified Benchmark Baseline (VisA PCB1, CC BY 4.0)

Evaluated on the untouched held-out `test` split (`n = 60`, `30` pixel masks) using `mobilenet_v3_small_v1` + `patchcore_lite` (`512px`, `grid_size=32`, `max_memory_patches=4096`, `recall_at_min(0.95)`, `--calibrate-pixel`, `--pixel-smooth-sigma 8.0`):

| Metric | Held-Out `test` Result |
|---|---:|
| **Image AUROC / AP** | **`0.9978 / 0.9978`** |
| **Image Precision / Recall / F1** | `1.0000 / 0.6667 / 0.8000` |
| **Image FPR** | **`0.0000`** |
| **Pixel AUROC / Pixel AP / AU-PRO** | **`0.9160 / 0.1328 / 0.6903`** |
| **Mean Pixel IoU / Dice** | **`0.0279 / 0.0475`** |
| **Mean Latency / RSS** | `105.57 ms` / `420.8 MB` |

---

## Tech Stack

- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2 + SQLite (WAL + safe additive migrations), PyTorch (CPU-safe), torchvision, OpenCV, Pillow, NumPy, SciPy, scikit-learn.
- **Frontend**: React 19, TypeScript, Vite (7-tab UI: Inspect, Batch, Datasets, Models, Benchmarks, History, System).
- **Quality & Ops**: Ruff, Pytest (`45/45` passing), Playwright + Microsoft Edge E2E, `doctor.ps1`, `verify_all.ps1`, `backup.ps1`, `restore.ps1`.

---

## Quick Start (Windows PowerShell)

```powershell
# 1. Configure project-local caches & verify environment
. ".\scripts\env.ps1"
.\scripts\doctor.ps1

# 2. Launch Backend (http://127.0.0.1:8000/docs) & Frontend (http://localhost:5173)
.\scripts\start_dev.ps1

# 3. Run full verification (Ruff + Pytest + Vite build)
.\scripts\verify_all.ps1
```

---

## Documentation

- [System Architecture](docs/architecture/ARCHITECTURE.md)
- [Requirement Traceability Matrix](docs/project/REQUIREMENT_TRACEABILITY.md)
- [Phase 13 Localisation Baseline Report](docs/research/PHASE_13_LOCALISATION_REPORT.md)
- [Phase 18 Novelty Warning Integration](docs/research/PHASE_18_NOVELTY_WARNING_INTEGRATION_REPORT.md)
- [Phase 19 E2E & Release Audit](docs/research/PHASE_19_E2E_AND_RELEASE_AUDIT.md)
- [Live Progress Tracker](docs/handovers/LIVE_PROGRESS.md)
