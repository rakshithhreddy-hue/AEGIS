# AEGIS — Spatial Intelligence

Software-only, local-first industrial static-image visual anomaly detection, localisation, quality gating, and evidence reporting platform.

> **Scope**: Static images only. Video analysis, temporal anomaly detection, surveillance, and VIGIL functionality are explicitly outside scope.

## Authorised Project Root
`F:\ENGINEERING PROJECTS\AEGIS` — All code, virtual environments, caches, datasets, databases, model artifacts, uploads, logs, and reports reside inside this root.

## Architecture
- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2 + SQLite, OpenCV, Pillow, NumPy, SciPy, scikit-learn.
  - `engines/ingestion.py`: Content-verified static image ingestion (JPEG/PNG/BMP/TIFF/WebP), decompression-bomb guard, EXIF handling, SHA-256 hashing, untouched original preservation.
  - `engines/quality.py`: Blur, illumination, contrast, clipping, noise, resolution gating & abstention recommendations.
  - `engines/preprocessing.py`: Aspect-ratio-preserving letterbox resize & exact inverse coordinate mapping.
  - `engines/features.py`: Pluggable multi-scale patch texture/gradient/color descriptor (`multiscale_texture_v1`).
  - `engines/anomaly.py`: Genuine unsupervised `padim_lite` (regularized Mahalanobis Gaussian) and `patchcore_lite` (memory-bank k-NN with coreset cap).
  - `engines/spatial.py`: Full-resolution Inferno heatmap, overlay with bounding boxes, binary mask, connected-region analysis.
- **Frontend**: React 19, TypeScript, Vite — Inspect, Models, History, and System Telemetry views.

## Quick Start (Windows PowerShell)
```powershell
. "F:\ENGINEERING PROJECTS\AEGIS\scripts\env.ps1"
.\scripts\start_dev.ps1
```
- Backend API: `http://127.0.0.1:8000/docs`
- Frontend UI: `http://localhost:5173`

## Running Tests
```powershell
. "F:\ENGINEERING PROJECTS\AEGIS\scripts\env.ps1"
.\backend\.venv\Scripts\pytest.exe backend\tests
```

## Documentation
- [Research & Competitive Intelligence](docs/research/RESEARCH_REPORT.md)
- [Product Specification](docs/specs/PRODUCT_SPEC.md)
- [System Architecture](docs/architecture/ARCHITECTURE.md)
- [Live Progress Tracker](docs/handovers/LIVE_PROGRESS.md)
- [Continuation Prompt](docs/handovers/NEW_ACCOUNT_STARTER_PROMPT.md)

## Known Limitations
- Default anomaly scores are **uncalibrated distance scores** relative to the fitted normal reference set — not calibrated probabilities or proof of physical defect causes.
- Default `multiscale_texture_v1` descriptor is optimized for surface/texture anomalies on low-RAM CPU hardware; deep CNN/foundation extractors are documented as future pluggable extensions.
