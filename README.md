<div align="center">

![AEGIS — Spatial Intelligence](docs/github-assets/aegis-banner.svg)

# AEGIS — Spatial Intelligence

**Local-first, software-only, static-image industrial visual anomaly detection, spatial defect localisation, reliability evaluation, and evidence-backed inspection platform.**

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](#tech-stack)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](#tech-stack)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](#tech-stack)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.x-3178C6?logo=typescript&logoColor=white)](#tech-stack)
[![Pytest](https://img.shields.io/badge/Pytest-45%20Passed-16A34A)](#verification--quality)

</div>

> **Strict Project Scope**: AEGIS is a **static-image-only** industrial inspection platform. Video processing, VIGIL, physical hardware integration, cloud microservices, and unverified confidence percentages are explicitly excluded.

---

## Why AEGIS?

Industrial quality engineers need anomaly detection that runs **locally on modest CPU hardware** without cloud dependencies, silently fabricated confidence percentages, or data leakage between validation and held-out test sets.

AEGIS solves this by combining:
1. **Objective Image Quality Gating** — rejects blurry, clipped, or poorly lit images before scoring (`abstained` / `unusable_image`).
2. **Unsupervised Normal-Reference Detection** — `padim_lite` (Mahalanobis) and `patchcore_lite` (coreset memory-bank k-NN) trained strictly on normal samples.
3. **Exact Spatial Localisation** — aspect-preserving `letterbox_v1` preprocessing with exact inverse coordinate mapping, Inferno heatmaps, bounding-box overlays, binary masks, and Hann-weighted overlap tiling.
4. **Validation-Only Calibration** — `youden`, `f1`, `recall_at_min`, `precision_at_min`, and decoupled pixel calibration (`pixel_dice_max`) tuned strictly on `val` splits.
5. **Evidence-Backed Human Review** — reliability states, operator review decisions/notes, bounded sequential batch processing, and JSON / Regions CSV / Evidence ZIP exports.

---

## System Architecture

![AEGIS System Architecture](docs/github-assets/aegis-architecture.svg)
*Illustrative architecture diagram of the modular monolith (`backend/src/aegis/` + `frontend/src/` + SQLite WAL).*

---

## Inspection & Reliability Workflow

![AEGIS Inspection Workflow](docs/github-assets/aegis-inspection-workflow.svg)
*Illustrative inspection pipeline showing primary PatchCore-Lite authority and complementary experimental novelty warning.*

---

## Live Application Evidence (Playwright + Microsoft Edge E2E)

### 1. Defect Inspection & Spatial Localisation
![AEGIS Defect Inspection](docs/evidence/e2e/03_inspect_defect.png)
*Actual application screenshot: defect overlay with bounding boxes, uncalibrated raw distance score, reliability state, and human review panel.*

### 2. Complementary Experimental Novelty & Disagreement Warning
![AEGIS Novelty Warning](docs/evidence/phase19_e2e/03_novelty_warning.png)
*Actual application screenshot: Phase 18 compatibility-scoped `EXPERIMENTAL NOVELTY WARNING` and `MODEL DISAGREEMENT` badge surfacing possible domain shift without overriding the primary decision.*

### 3. Validation-Only Benchmarking
![AEGIS Benchmarks](docs/evidence/e2e/05_benchmarks.png)
*Actual application screenshot: validation-only benchmark evaluation and threshold promotion UI.*

---

## Verified Benchmark Results (VisA PCB1, CC BY 4.0)

![AEGIS VisA PCB1 Benchmark Progression](docs/github-assets/aegis-benchmark-chart.svg)

Evaluated on the untouched held-out `test` split (`n = 60`, `30` pixel masks) of `data/datasets/visa_pcb1/` using `mobilenet_v3_small_v1` + `patchcore_lite` (`512px`, `grid_size=32`, `max_memory_patches=4096`):

| Phase / Configuration | Img AUROC | Img AP | FPR | Pixel AUROC | Pixel AP | AU-PRO | IoU / Dice | Latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Phase 10B (`recall_at_min`) | `0.9978` | `0.9978` | `0.0000` | `0.9150` | `0.1280` | `0.6876` | `0.0238 / 0.0392` | `108.4 ms` |
| Phase 12 (`+ --calibrate-pixel`) | `0.9978` | `0.9978` | `0.0000` | `0.9150` | `0.1280` | `0.6876` | `0.0279 / 0.0474` | `90.3 ms` |
| **Phase 13 (`+ sigma=8.0`) — Baseline** | **`0.9978`** | **`0.9978`** | **`0.0000`** | `0.9160` | **`0.1328`** | `0.6903` | **`0.0279 / 0.0475`** | `105.6 ms` |
| Phase 15 Hybrid *(not promoted)* | `0.9978` | `0.9978` | `0.0000` | `0.9146` | `0.0935` | **`0.7306`** | `0.0095 / 0.0180` | `258.0 ms` |
| Phase 16 `zscore_blend_50` *(not promoted)* | `0.9978` | `0.9978` | `0.0000` | **`0.9194`** | `0.1184` | `0.7244` | `0.0213 / 0.0373` | `476.1 ms` |

- **Phase 17 Complementary Novelty (`val`-calibrated `1.2279`)**: Held-out `test` `AUROC 0.9511`, `AP 0.9429`, `Recall 1.0000`, `Precision 0.8824`, `F1 0.9375`, `34.68 ms`/image.
- **Experimental / Deferred**: `structural.py` (`AEGIS-REQ-14`, `50%` FPR on PCB1) and `novelty.py` (`AEGIS-REQ-15`) remain `EXPERIMENTAL`; `resnet18_v1` (`AEGIS-REQ-07`) is deferred until host free RAM exceeds `2.0 GB`.

---

## Tech Stack

- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2 + SQLite (WAL + safe additive migrations), PyTorch (CPU-safe), torchvision, OpenCV, Pillow, NumPy, SciPy, scikit-learn.
- **Frontend**: React 19, TypeScript, Vite (7-tab UI: Inspect, Batch, Datasets, Models, Benchmarks, History, System).
- **Security & Ops**: `ensure_within_root()`, `sanitize_filename()`, SHA-256 model artifact verification, `doctor.ps1`, `verify_all.ps1`, `backup.ps1`, `restore.ps1`.

---

## Quick Start (Windows PowerShell)

```powershell
# 1. Configure project-local caches & verify environment
. ".\scripts\env.ps1"
.\scripts\doctor.ps1

# 2. Launch Backend (http://127.0.0.1:8000/docs) & Frontend (http://localhost:5173)
.\scripts\start_dev.ps1
```

---

## Verification & Quality

```powershell
.\scripts\verify_all.ps1
```
- **Ruff**: `All checks passed!`
- **Pytest**: `45 passed, 1 warning`
- **Frontend Build**: `tsc -b && vite build` passed
- **Live E2E**: 4/4 novelty UI states verified in headless Microsoft Edge (`0` console/HTTP errors)

---

## Documentation

- [System Architecture](docs/architecture/ARCHITECTURE.md)
- [Requirement Traceability Matrix](docs/project/REQUIREMENT_TRACEABILITY.md)
- [Defect Register](docs/quality/DEFECT_REGISTER.md)
- [Phase 13 Localisation Baseline Report](docs/research/PHASE_13_LOCALISATION_REPORT.md)
- [Phase 18 Novelty Warning Integration](docs/research/PHASE_18_NOVELTY_WARNING_INTEGRATION_REPORT.md)
- [Phase 19 E2E & Release Audit](docs/research/PHASE_19_E2E_AND_RELEASE_AUDIT.md)
- [Live Progress Tracker](docs/handovers/LIVE_PROGRESS.md)
