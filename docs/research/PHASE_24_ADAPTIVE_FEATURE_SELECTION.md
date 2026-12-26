# Phase 24 — Adaptive Feature Selection Engine & Dataset Reliability

**Date**: `2026-12-26`  
**Repository**: `F:\ENGINEERING PROJECTS\AEGIS` (`master`)

---

## 1. Engineering Objective

Implement a reusable, evidence-driven, validation-only feature extractor selection engine (`backend/src/aegis/engines/model_selection.py`), CLI (`scripts/select_extractor.py`), and permanent dataset mask reliability (`resolve_ground_truth_mask()` in `datasets.py` + category-aware extraction in `prepare_visa_pcb1.py`) without hardcoding category names or leaking `test` data.

---

## 2. Implemented Architecture

1. **Dataset & Mask Reliability (`backend/src/aegis/engines/datasets.py`, `scripts/prepare_visa_pcb1.py`)**:
   - Added `resolve_ground_truth_mask(ds_dir, split_name, img_path, expected_hw)` supporting `<stem>.png`, `<stem>_mask.png`, and `<stem>_gt.png`, while rejecting ambiguous multi-matches, corrupt masks, and dimension mismatches.
   - Generalised `scripts/prepare_visa_pcb1.py` with `safe_extract_visa_category(..., category=...)` while preserving `safe_extract_pcb1()` backwards compatibility.
2. **Adaptive Feature Selection Engine (`backend/src/aegis/engines/model_selection.py`)**:
   - `select_best_extractor()` enforces `split == "val"` (rejects `test`), fits `PatchCoreLiteDetector` on `train/normal` only, calibrates thresholds on `val` only, and audits pixel masks (`expected_masks`, `matched_masks`, `missing_masks`, `rejected_masks`).
   - Supports 4 policies (`balanced`, `defect_sensitive`, `false_alarm_sensitive`, `resource_efficient`), resource-aware exclusion (`min_free_ram_gb`), failure isolation, deterministic tie-breaking, and `RecommendationRecord.is_stale()` fingerprinting.
   - Never modifies active inspection models automatically.
3. **CLI (`scripts/select_extractor.py`)**:
   - Confines all paths via `ensure_within_root()`, runs sequentially, and outputs structured JSON + CSV.

---

## 3. Validation-Only Comparisons (`train/normal` + `val` only, `balanced` policy)

| Dataset | Candidate | Status | AUROC | AP | F1 | Recall | FPR | Mean Latency |
|---|---|---|---|---|---|---|---|---|
| `visa_pcb1` | `mobilenet_v3_small_v1` | **Recommended** | **0.8600** | **0.8101** | **0.9091** | **1.0000** | **0.2000** | 48.78 ms |
| `visa_pcb1` | `multiscale_texture_v1` | Rejected (`auroc < 0.70`, `fpr > 0.35`) | 0.6775 | 0.6881 | 0.7600 | 0.9500 | 0.5500 | 160.74 ms |
| `visa_pcb2` | `mobilenet_v3_small_v1` | Rejected (`auroc < 0.70`, `recall < 0.75`) | 0.6975 | 0.7665 | 0.6842 | 0.6500 | 0.2500 | 47.21 ms |
| `visa_pcb2` | `multiscale_texture_v1` | **Recommended** | **0.8925** | **0.9272** | **0.8718** | **0.8500** | **0.1000** | 154.95 ms |

---

## 4. Reproducible Commands

```powershell
.\scripts\env.ps1
.\backend\.venv\Scripts\python.exe scripts\select_extractor.py --dataset data/datasets/visa_pcb1 --policy balanced --output reports/benchmarks/phase24_select_pcb1_balanced.json --csv reports/benchmarks/phase24_select_pcb1_balanced.csv
.\backend\.venv\Scripts\python.exe scripts\select_extractor.py --dataset data/datasets/visa_pcb2 --policy balanced --output reports/benchmarks/phase24_select_pcb2_balanced.json --csv reports/benchmarks/phase24_select_pcb2_balanced.csv
```
