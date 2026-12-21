# AEGIS — Phase 18 Report: Calibrated Novelty Warning, Model Disagreement & Reliability Integration

- **Date**: `2026-12-21`
- **Previous Verified Commit**: `e9b9546` (Phase 17)
- **Production Baseline Preserved**: **Phase 13 (`0e05bf5`)** (`Image AUROC 0.9978`, `Pixel AUROC 0.9160`, `Pixel AP 0.1328`, `AU-PRO 0.6903`, `IoU 0.0279`, `Dice 0.0475`)
- **Non-Goals**: Did **not** replace PatchCore-Lite, did **not** hardcode `1.2279` anywhere in runtime code, did **not** integrate `structural.py` (`DEF-016`: `50%` FPR), and did **not** add video/VIGIL or hardware integration.

## 1. Compatibility-Scoped Calibration Contract (`backend/src/aegis/engines/novelty.py`)
Added `NoveltyCalibrationRecord` with deterministic SHA-256 `compatibility_fingerprint`:
- `calibration_id`, `primary_model_id`, `feature_extractor`, `detector_algorithm`, `product_category`, `preprocessing_version` (`letterbox_v1`), `image_size`, `grid_size`, `reference_dataset`, `validation_split` (must be `"val"` — `"test"` rejected), `threshold_method`, `threshold` (finite & `>0`), `baseline_nn_distance`, `validation_metrics`, `calibrated_at`, `experimental=True`, `compatibility_fingerprint`.
- `check_novelty_calibration_compatibility()` rejects missing, invalid-split, missing-category, mismatched-model/extractor/algorithm/size/grid/preprocessing/category, or tampered-fingerprint records.

## 2. Decision Matrix (`evaluate_novelty_warning()`)
The primary Phase 13 detector **always remains authoritative**:
1. Primary `NORMAL` + novelty normal → preserve `NORMAL`, `novelty_status="normal_range"`, `disagreement=False`, `human_review_recommended=False`.
2. Primary `NORMAL` + novelty warning → preserve `NORMAL`, `novelty_status="warning"`, `disagreement=True`, `human_review_recommended=True`.
3. Primary `ANOMALOUS` + novelty warning → preserve `ANOMALOUS`, `novelty_status="warning"`, `disagreement=False`, `human_review_recommended=True`.
4. Primary `ANOMALOUS` + novelty normal → preserve `ANOMALOUS`, `novelty_status="normal_range"`, `disagreement=True`, `human_review_recommended=True`.
5. Missing / incompatible calibration → `novelty_status="unavailable"`, primary untouched.
6. Secondary failure / non-finite score → `novelty_status="error"` (bounded diagnostic), primary inspection still succeeds.

## 3. Persistence, API, Exports & UI Integration
- **SQLite Safe Additive Migrations (`db/models.py`, `db/session.py`)**: Added `novelty_status`, `novelty_score`, `novelty_threshold`, `novelty_calibration_id`, `novelty_experimental`, `novelty_warning_reason`, `primary_novelty_disagreement`, `human_review_recommended` on `inspections`.
- **Service (`services/inspection.py`)**: Reuses the already-extracted `features` tensor (**zero duplicate feature extraction**). Writes full novelty provenance and disclaimer to `provenance_json` and `report.json` (included in Evidence ZIP bundles).
- **API (`schemas/__init__.py`, `api/routes.py`)**: Backward-compatible optional fields on `InspectionOut`.
- **Frontend (`frontend/src/types.ts`, `frontend/src/App.tsx`)**: Renders accessible `data-testid="novelty-panel"` with `EXPERIMENTAL NOVELTY WARNING`, `MODEL DISAGREEMENT`, `NOVELTY: NORMAL RANGE (EXP.)`, `NOVELTY CHECK ERROR`, or `NOVELTY: UNAVAILABLE`. Never calls novelty score a probability or confidence percentage.

## 4. Phase 17 Evidence & Limitations
- Held-out VisA PCB1 (`test`, `n=60`, `val`-calibrated `1.2279`): `AUROC 0.9511`, `AP 0.9429`, `R 1.0000`, `P 0.8824`, `F1 0.9375`, `FPR 0.1333`, `34.68 ms`/image.
- **Limitation**: Threshold `1.2279` applies **only** to the compatible VisA PCB1 MobileNetV3-Small (`512px/g16`) calibration scope. By default, models without a compatible `NoveltyCalibrationRecord` safely report `novelty_status="unavailable"`.
- Module remains `EXPERIMENTAL` (`AEGIS-REQ-15`).

## 5. Verification
- Regression tests added in `backend/tests/test_phase18.py` (compatibility rejection, decision matrix, exact threshold boundary, non-finite rejection, primary decision preservation, failure isolation, report persistence).
- Full `scripts/verify_all.ps1` output recorded in `docs/handovers/LIVE_PROGRESS.md`.
