# Phase 25 — Adaptive Model Recommendation, API Integration & Interactive Dashboard

**Date**: `2026-12-26`  
**Repository**: `F:\ENGINEERING PROJECTS\AEGIS` (`master`)  
**Engineering Commit**: `9e94b58`

---

## 1. Summary

Phase 25 integrated the Phase 24 adaptive feature-extractor selection engine (`model_selection.py`) into the AEGIS FastAPI backend, SQLite database, and React 19 dashboard without modifying active inspection models or touching held-out `test` data.

---

## 2. Implemented Architecture

- **Validation Correctness Hardening (`backend/src/aegis/engines/model_selection.py`)**:
  - Added deterministic `StratifiedKFold` out-of-fold threshold evaluation when `n_pos >= 3` and `n_neg >= 3`, keeping `train/normal` fitting and `val`-only selection isolated from `test`.
- **Database (`backend/src/aegis/db/models.py`)**:
  - Added `RecommendationRun` ORM model (`recommendation_runs`) with dataset/config fingerprints, progress fields (`status`, `current_candidate`, `completed_candidates`, `total_candidates`), `cancel_requested`, `review_state`, `review_notes`, and `draft_model_id`.
- **Service (`backend/src/aegis/services/recommendations.py`)**:
  - `create_recommendation_run()`: validates dataset/policy/candidates, rejects duplicate active runs (`409`).
  - `execute_recommendation_run()`: sequential CPU execution under `threading.Semaphore(1)` with cooperative cancellation and failure isolation.
  - `mark_interrupted_recommendation_runs()`: restart recovery.
  - `is_recommendation_stale()`: fingerprint comparison against current dataset and config.
  - `approve_recommendation_run()`: rejects incomplete/failed/cancelled/stale/insufficient runs; creates a `draft` `ReferenceModelRecord` with `is_active=False` (never auto-activates).
  - `reject_recommendation_run()` & `serialize_recommendation_run()`.
- **FastAPI Endpoints (`backend/src/aegis/api/routes.py`)**:
  - `POST /api/v1/recommendations` (`202 Accepted`)
  - `GET /api/v1/recommendations`
  - `GET /api/v1/recommendations/{run_id}`
  - `POST /api/v1/recommendations/{run_id}/cancel`
  - `POST /api/v1/recommendations/{run_id}/approve`
  - `POST /api/v1/recommendations/{run_id}/reject`
  - `GET /api/v1/recommendations/{run_id}/export`
- **Frontend (`frontend/src/RecommendationsTab.tsx`, `frontend/src/App.tsx`)**:
  - Added `Recommendations` tab while preserving all 7 existing tabs (`Inspect`, `Batch`, `Datasets`, `Models`, `Benchmarks`, `History`, `System`).
  - Displays dataset/policy/candidate selectors, live polling progress with cleanup on unmount, candidate comparison table (`N/A` for unavailable metrics), staleness badge, rejection reasons, approve/reject controls, and JSON export link.

---

## 3. Validation-Only Comparisons (Phase 24/25 Reference)

| Dataset | Recommended | Rejected | Policy |
|---|---|---|---|
| `visa_pcb1` | `mobilenet_v3_small_v1` (`AUROC=0.8600`, `F1=0.9091`, `Recall=1.0000`, `FPR=0.2000`) | `multiscale_texture_v1` (`auroc 0.6775 < 0.70`, `fpr 0.5500 > 0.35`) | `balanced` |
| `visa_pcb2` | `multiscale_texture_v1` (`AUROC=0.8925`, `F1=0.8718`, `Recall=0.8500`, `FPR=0.1000`) | `mobilenet_v3_small_v1` (`auroc 0.6975 < 0.70`, `recall 0.6500 < 0.75`) | `balanced` |

---

## 4. Verification Results

- `.\scripts\verify_all.ps1` -> **EXIT 0**
  - Ruff static checks: **All checks passed**
  - Pytest: **55 passed, 1 warning** in `163.50s` (includes `test_phase24.py` and `test_phase25.py`)
  - Frontend `tsc -b && vite build`: **built in 1.46s**
- Playwright live E2E for the new `Recommendations` tab was **not re-run** in Phase 25 (deferred to keep host RAM safe; existing Phase 19 E2E remains historical evidence).

---

## 5. Limitations & Open Defects

- `DEF-010`: `resnet18_v1` verification deferred until host free RAM exceeds `2.0 GB`.
- `DEF-012`: `StarletteDeprecationWarning` for `httpx` with `TestClient` (non-blocking).
- `DEF-016`: `structural.py` global Otsu FPR on VisA PCB1 `val` (experimental).
- `DEF-018`: Category-dependent `mobilenet_v3_small_v1` weakness on `pcb2`.
