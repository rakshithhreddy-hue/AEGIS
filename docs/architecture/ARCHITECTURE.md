# Section 09 — System Architecture

## 1. Architectural Style
**Modular Monolith** (local-first):
- **Backend**: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 + SQLite, OpenCV (`opencv-python-headless`), Pillow, NumPy, scikit-learn, SciPy.
- **Frontend**: React 19, TypeScript, Vite, Tailwind-free clean industrial CSS design system (crisp dark/light telemetry UI, interactive heatmap overlay slider, region inspector table).
- **Storage**: All runtime files confined under `F:\ENGINEERING PROJECTS\AEGIS\data\` (`uploads`, `derived`, `models`, `features`, `db`, `reports`, `exports`).

> Rationale: Avoids unnecessary distributed infrastructure (Kubernetes/Redis/Celery/Kafka) given the verified single-machine 8 GB RAM constraint. Clean service/repository boundaries allow migrating SQLite → PostgreSQL or plugging in ONNX/Anomalib detectors later.

## 2. Module Boundaries & Dependency Direction
```
frontend (React/TS)
    ↓ HTTP/JSON (REST API)
backend/src/aegis/api/          # Route handlers & error mapping
    ↓
backend/src/aegis/services/     # Orchestration (inspection, model training, reports)
    ↓
backend/src/aegis/engines/      # Pure domain AI/CV engines (no HTTP/DB coupling)
    ├── ingestion.py            # Validation, hashing, safe decode, EXIF handling
    ├── quality.py              # Blur, exposure, contrast, noise, clipping, gating
    ├── preprocessing.py        # Resize, pad, aspect-ratio, inverse coordinate map
    ├── features.py             # Multi-scale patch feature extractors (pluggable)
    ├── anomaly.py              # PaDiM-lite & PatchCore-lite detectors
    └── spatial.py              # Heatmaps, overlays, masks, connected regions, bboxes
    ↓
backend/src/aegis/db/           # SQLAlchemy ORM models & session management
backend/src/aegis/core/         # Settings, safe path confinement, logging, hardware probe
```

## 3. Key Architectural Decisions
1. **Confinement Guard (`core/paths.py`)**: Every file read/write resolves via `Path.resolve()` and enforces `is_relative_to(AEGIS_ROOT)`, preventing traversal and symlink escapes.
2. **Coordinate Provenance (`TransformMeta`)**: Preprocessing records original `(W, H)`, resized `(W', H')`, and padding `(pad_x, pad_y)` so `spatial.py` accurately maps anomaly score maps back onto original image coordinates.
3. **Genuine Unsupervised Baseline**: `padim_lite` computes real per-patch Mahalanobis distance from normal-reference distributions; `patchcore_lite` uses real L2-normalized patch memory bank k-NN distances. Untrained models are rejected with explicit `409 Conflict` / domain error.
4. **Honest Evidence**: Scores are explicitly flagged as `score_is_calibrated: false` unless validated calibration data exists. Quality failures trigger `review_required: true` and `abstained: true` where configured.
5. **Memory Discipline**: Images resized to configurable max inspection edge (default 384 px) during feature extraction while preserving the untouched original for storage and final overlay alignment. Single-model cache with explicit unload endpoint.
