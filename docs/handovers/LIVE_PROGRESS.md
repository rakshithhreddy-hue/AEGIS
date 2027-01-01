# AEGIS — Live Progress Tracker

- **Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
- **Last Checkpoint**: `2026-12-26T14:28+05:30`
- **Current Phase**: Phase 21 — Audit & Validation-Only Novelty Calibration Helper (`DEF-015` Mitigated) Complete
- **Full Industrial Requirement Inventory**: **21 / 24 (87.5%) verified**, **2 EXPERIMENTAL** (`AEGIS-REQ-14`, `AEGIS-REQ-15`), **1 PARTIALLY VERIFIED** (`AEGIS-REQ-07` ResNet18 deferred on `<2 GB` RAM hosts)
- **Critical / High Open Defects**: `0`

## Verified Results
- **Phase 10B (`93cd674`)**: `doctor.ps1` **10/10 PASS**, `verify_all.ps1` **EXIT 0** (33/33 passed, build `1.93s`).
  - `512px / g32 / recall_at_min / bank=4096`: Image AUROC **`0.9978`**, AP **`0.9978`**, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, latency `108.42 ms`, RSS `419.6 MB`.
- **Phase 11 (`5d1ffa0`)**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **35 passed, 0 failed, 0 skipped, 1 warning** (196.08s), Frontend `tsc -b && vite build` passed in **1.82s**.
  - Added `select_pixel_validation_threshold()` in `backend/src/aegis/engines/evaluation.py` (validation-only max Dice/IoU pixel threshold decoupled from image-level threshold).
  - Added `backend/tests/test_phase11.py`.
- **Phase 12 (`2730672`)**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **36 passed, 1 warning** (`59.48s`), Frontend `tsc -b && vite build` **`1.24s`**.
  - Wired `select_pixel_validation_threshold()` into `scripts/run_benchmark.py` via `--calibrate-pixel` / `--pixel-candidates` (strictly `val`-only, never tunes on `test`).
  - Added `backend/tests/test_phase12.py`.
  - VisA PCB1 held-out `test` (`512px / g32 / bank=4096 / recall_at_min`): Image AUROC **`0.9978`**, AP **`0.9978`**, P/R/F1 `1.0000 / 0.6667 / 0.8000`, FPR `0.0000`, Pixel AUROC **`0.9150`**, Pixel AP **`0.1280`**, AU-PRO **`0.6876`**, IoU **`0.0238 → 0.0279` (+17.2%)**, Dice **`0.0392 → 0.0474` (+20.9%)**, pixel thr `10.8413` vs image thr `11.0829`.
- **Phase 13 (`0e05bf5`)**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **37 passed, 1 warning** (`47.71s`), Frontend `tsc -b && vite build` **`2.96s`**.
  - Diagnosed `val`-only root cause of low Pixel AP (`0.2129%` mean defect area, `bg_p99=10.1081 > mean_gt=9.4708`, tiny `<0.2%` AP `0.0309` vs small `0.2–1.0%` AP `0.1200`).
  - Added optional `--pixel-smooth-sigma` to `scripts/run_benchmark.py` and `backend/tests/test_phase13.py`.
  - VisA PCB1 held-out `test` (`val`-selected `sigma=8.0`): Image AUROC **`0.9978`** preserved, Pixel AUROC **`0.9160`**, Pixel AP **`0.1280 → 0.1328` (+3.75%)**, AU-PRO **`0.6876 → 0.6903`**, IoU **`0.0279`**, Dice **`0.0475`**, RSS `420.8 MB`.
- **Phase 14 (negative/trade-off result, `val`-only)**:
  - Tested overlap-aware tiling (`tile_size=512`, `overlap=0.25`, `256px/g16/b4096`) strictly on `val` (`data/reports/phase14_tiling_val_experiment.json`); **did NOT touch `test`**.
  - Localisation improved (`Pixel AP 0.0764→0.0947`, `AU-PRO 0.8175→0.8415`, `IoU 0.0583→0.0692`, `Dice 0.1027→0.1223`), but image-level detection regressed severely (`AUROC 0.9650→0.8275`, `FPR 0.05→0.55`), with `4.04×` latency (`427 ms`) and `+108.5 MB` RSS (`529.3 MB`).
  - **Rejected** as standalone replacement; Phase 13 (`0e05bf5`) remains the baseline.

- **Phase 15 (verified research result; Phase 13 preserved)**:
  - Implemented `scripts/phase15_hybrid_experiment.py` (Stage 1 full-image gating + conditional Stage 2 overlap tiling on flagged images only).
  - `val` (`n=40`): preserved Image AUROC `0.9650` / FPR `0.05`, improved Pixel AP `0.0764→0.0980` (+28.3%), AU-PRO `0.8175→0.8395`, IoU `0.0583→0.0737` (+26.4%), Dice `0.1027→0.1291` (+25.7%), Stage 2 invoked `50.0%`, RSS `420.1 MB`.
  - Held-out `test` (`n=60`, single run): preserved Image AUROC **`0.9978`** / FPR **`0.0000`**, Stage 2 invoked `33.3%`, latency `258.0 ms`, **AU-PRO improved `0.6903→0.7306` (+0.0403)**, **but** Pixel AP `0.1328→0.0935`, IoU `0.0279→0.0095`, Dice `0.0475→0.0180` due to Stage 1/Stage 2 score-scale mismatch with a single pixel threshold. **Not promoted** over Phase 13 (`0e05bf5`).

- **Phase 16 (recovered, audited, verified; Phase 13 preserved)**:
  - Preserved recovered `data/reports/phase16_alignment_val.json` and `data/reports/phase16_alignment_final_test.json` unchanged; hardened `scripts/phase16_alignment_experiment.py` (NaN/Inf, zero-var, shape mismatch, invalid strategy checks, metadata fields) and added `backend/tests/test_phase16.py`.
  - `val` (`n=40`): `zscore_blend_50` won (Pixel AP `0.0764→0.1123`, AU-PRO `0.8175→0.8486`, Pixel AUROC `0.9471→0.9563`, IoU `0.0583→0.0711`, Dice `0.1027→0.1248`; Stage 1 Image AUROC `0.9650`, FPR `0.0500`; `aligned_blend_50` is affine-equivalent).
  - Held-out `test` (`n=60`, single frozen run `zscore_blend_50`): preserved Image AUROC **`0.9978`** / FPR **`0.0000`** (S2 `33.3%`), achieved best **Pixel AUROC `0.9194`** and **AU-PRO `0.7244`** (`+0.0341` vs P13), recovered most of P15's regression (AP `0.0935→0.1184`, IoU `0.0095→0.0213`, Dice `0.0180→0.0373`), **but** remained below P13 on Pixel AP (`0.1328`), IoU (`0.0279`), and Dice (`0.0475`) at `476.1 ms` / `742.3 MB` RSS. **Rejected for default promotion**; Phase 13 (`0e05bf5`) remains baseline.
  - `scripts/verify_all.ps1`: **EXIT 0** — Ruff `All checks passed!`, Pytest **`40 passed, 1 warning`** (`36.54s`), Frontend build **`1.55s`**.

- **Phase 17 (verified; Phase 13 remains production baseline)**:
  - Evaluated `StructuralLayoutChecker` (`AEGIS-REQ-14`) on VisA PCB1 `val` (`n=40`): `1.223 ms`/image, `recall=1.0000`, `precision=0.6667`, `FPR=0.5000` (`DEF-016`: remains `EXPERIMENTAL`).
  - Evaluated `LightweightNoveltyDetector` (`AEGIS-REQ-15`, MobileNetV3-Small `128-dim` global mean+std): default hardcoded threshold `2.0` missed **`93.3%`** of held-out `test` anomalies (`F1=0.1250`, `DEF-015`). Validation-calibrated Youden threshold **`1.2279`** achieved held-out `test` **`AUROC=0.9511`**, **`AP=0.9429`**, **`Recall=1.0000` (`30/30`)**, **`Precision=0.8824`**, **`F1=0.9375`**, `FPR=0.1333`, **`34.68 ms`/image**.
  - Added `backend/tests/test_phase17.py` and `docs/research/PHASE_17_EXPERIMENTAL_VALIDATION_REPORT.md`.
  - `scripts/verify_all.ps1`: **EXIT 0** — Ruff `All checks passed!`, Pytest **`42 passed, 1 warning`** (`18.99s`), Frontend build **`878ms`**.

- **Phase 18 (verified; Phase 13 remains production baseline)**:
  - Added compatibility-scoped `NoveltyCalibrationRecord` (SHA-256 fingerprint, `val`-only split enforced, no hardcoded `1.2279`), `check_novelty_calibration_compatibility()`, and `evaluate_novelty_warning()` in `backend/src/aegis/engines/novelty.py`.
  - Added safe additive SQLite columns on `inspections` (`db/models.py`, `db/session.py`), integrated complementary novelty scoring reusing extracted `features` in `services/inspection.py` (never overrides primary decision; handles missing/incompatible/error safely), updated `schemas/__init__.py`, `api/routes.py`, `report.json`, and accessible frontend badge panel (`frontend/src/types.ts`, `frontend/src/App.tsx`).
  - Added `backend/tests/test_phase18.py` and `docs/research/PHASE_18_NOVELTY_WARNING_INTEGRATION_REPORT.md`.
  - `scripts/verify_all.ps1`: **EXIT 0** — Ruff `All checks passed!`, Pytest **`45 passed, 1 warning`** (`23.76s`), Frontend build **`1.18s`**.

- **Phase 19 (verified; Phase 13 remains production baseline)**:
  - Executed live Playwright E2E (`scripts/verify_phase19_e2e.py`, isolated SQLite + FastAPI + Vite dev server + headless Microsoft Edge, zero HTTP mocking): **EXIT 0**, `0` console errors, `0` failed requests.
  - Verified all 4 Phase 18 novelty badge UI states (`unavailable`, `normal_range`, `warning` + `MODEL DISAGREEMENT`, `error`) and visually inspected `03_novelty_warning.png` and `04_novelty_error.png`.
  - Audited API endpoint latency and `.gitignore` / ops scripts (`docs/research/PHASE_19_E2E_AND_RELEASE_AUDIT.md`); logged `DEF-017` (Low: cold-start `12.9s` on `GET /api/v1/models/extractors` due to lazy `torch`/`torchvision` import).

- **Phase 20 (verified; Phase 13 remains production baseline)**:
  - Fixed **`DEF-017`** in `backend/src/aegis/engines/features.py`: `list_extractors()` no longer imports `torch`/`torchvision` on cold metadata probes (checks `sys.modules.get("torch")` only when already loaded).
  - Cold-start `list_extractors()` latency dropped **`12,915 ms → 110.39 ms` (117× faster)** with `torch=false`, `torchvision=false`, `mobilenet_cached=true`.
  - Added `backend/tests/test_phase20.py`; `scripts/verify_all.ps1`: **EXIT 0** — Ruff `All checks passed!`, Pytest **`46 passed, 1 warning`** (`88.53s`), Frontend build **`1.08s`**.

- **Phase 21 (verified; Phase 13 remains production baseline)**:
  - Audited remaining requirements/defects at `0.98 GB` free RAM (`resnet18_v1` `DEF-010` remains deferred).
  - Implemented `calibrate_novelty_record()` in `backend/src/aegis/engines/novelty.py` (mitigates `DEF-015` by enforcing `validation_split="val"`, required `product_category`, finite `>0` threshold, and SHA-256 fingerprinting).
  - Added `backend/tests/test_phase21.py`; `scripts/verify_all.ps1`: **EXIT 0** — Ruff `All checks passed!`, Pytest **`47 passed, 1 warning`** (`35.57s`), Frontend build **`964ms`**.

## Next Recommended Tasks
1. Collect/augment clean real `solder_void`, `burn`, and `physical_damage` crops to recover `v3_clean_test` macro F1 (`0.8337 → 0.8122`) while preserving `PCBSPDefect` accuracy (`93.90%`).
2. Add internal/full-bleed connector-pin defect supervision to address `geometric_pin_row_v1`'s dark-margin limitation (`pcb3: 0/20`).
3. Re-evaluate `resnet18_v1` (`AEGIS-REQ-07`, `DEF-010`) only when free RAM exceeds `2.0 GB`.

## V3 Error Remediation Milestone (`2027-01-01`, Phase 13 Baseline Preserved)
- **Model**: `data/models/pcb_defect_detector_v3.pt` (`SHA-256: 50dc450f7d0d7593e3f8f50d372bd3c7a884be6bd423b3200d308a1f0fa83aa1`, `T_roi=0.85`, Stage 1 reused from `pcb_defect_detector_v2.pt`, `val_pixel_dice=0.5085`).
- **Training & Dataset**: `pcb_unified_manifest_v3.json` quarantined `214` synthetic cutout images, added `PCBSPDefect` (Zenodo `23307359`, CC BY 4.0: `train=1,179`, `val=1,179`, `test=3,519`), clean solder (`train=3,614`, `val=686`, `test=695`), excluded `visa_pcb2/val/anomaly/000.JPG` (`HIST-05`, `dHash=0`). Stage 2 val macro F1: **`0.9205`** (`4,493/1,890` crops) vs V2 `0.7984` (`3,840/1,569` crops — different val sets).
- **Locked Test Results** (`v2_vs_v3_locked_comparison.json`):
  - `V3 Clean Test` (`n=1,215`): V2 acc `0.8840` / macro F1 `0.8337` / weighted F1 `0.8821` / bin AUROC `0.9890` → V3 acc **`0.8897`** `[0.8709, 0.9061]` / macro F1 `0.8122` / weighted F1 **`0.8876`** / bin AUROC **`0.9919`** / bin F1 **`0.9763`**. `solder_bridge → oxidation`: **`6 → 0`** (was **`50`** on V2 original locked test `n=1,480`, `44` in quarantined cutouts).
  - `PCBSPDefect Locked Test` (`n=1,050`, 7 balanced classes): V2 acc `0.2067` / weighted F1 `0.1839` / 10-cls F1 `0.1287` → V3 acc **`0.9390`** `[0.9229, 0.9520]` / weighted F1 **`0.9393`** / 10-cls F1 **`0.6575`** / bin AUROC **`0.9822`**. `solder_bridge → oxidation`: **`4 → 1`**.
  - `Quarantined Cutout Test` (`n=253`): V2 acc `0.5178` → V3 acc `0.3676` (expected drop of synthetic cutout memorization).
- **HIST-01..07**: `HIST-01` D01 `solder_bridge` `63.45%`; `HIST-02` markup excluded; `HIST-03` raw ROI `burn` `81.23%` agrees with `14.83%` thermal saliency; `HIST-04` D01 `solder_bridge` `53.85%`; `HIST-05` bent pin caught `(533,234)` (experimental); `HIST-06` duplicate of `HIST-04`; `HIST-07` rejected as `UNSUPPORTED COMPOSITE IMAGE — REVIEW REQUIRED` (`lr_corr=0.8461`).
- **UI & API Integration**: `defect_classifier.py` prefers `v3→v2→v1`; `routes.py` serves `image_history_register_v3.json`; `App.tsx` displays V3 model/confidence, composite collage rejection reason, experimental pin findings, thermal override/disagreement provenance, and V3 Validation History Register column + `v3_marked` viewer.
- **PDF Report**: `docs/validation/complete_history/AEGIS_V3_ERROR_REMEDIATION_AND_VALIDATION_REPORT.pdf` (9 pages, all visually inspected, fixed confusion-matrix header collisions & split disclosures).
- **Verification**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **`110 passed, 1 warning`** (`93.40s`), Frontend `tsc -b && vite build` **`1.03s`**.

## External 33-Image Challenge, Active Learning, RL Triage & V4 Candidate (`2027-01-01`)
- **Independent Real-World Challenge Set**: `47` Wikimedia Commons candidates audited (CC0/PD/CC BY/CC BY-SA); **`33` accepted** (`32` single-board optical PCBs + `1` 2×2 collage gate test `CHAL-21`), **`14` rejected** honestly. Manifest: `data/datasets/external_challenge_v4/locked_challenge_manifest.json` (`0` exact SHA-256 & `0` dHash≤4 overlap with V2/V3/HIST-01..07).
- **V4 Candidate Checkpoint**: `data/models/pcb_defect_detector_v4.pt` (`SHA-256: 9ebfc5af99471e8f871543d2e1120858a698ac9f0c8846a7d2ec3f255889ade3`, `T_roi=1.15`, Focal CE `gamma=1.5`, `5,485` train / `1,970` val crops incl. `400` pixel-masked VisA PCB1–4 anomalies; `HIST-05` quarantined). **V2 & V3 preserved immutable; V3 remains default.**
- **Multi-Domain Locked Evaluation** (`v2_v3_v4_external_challenge_results.json`):
  - `V3 Clean Test` (`n=1,215`): V2 `0.8840` (`mf1=0.8337`) · V3 **`0.8897`** (`mf1=0.8122`) · V4 `0.8667` (`mf1=0.7961`; **`solder_void` recovered `0.696 → 0.881`**).
  - `PCBSPDefect Test` (`n=1,050`): V2 `0.2067` · V3 **`0.9390`** (`wf1=0.9393`) · V4 `0.9276` (`wf1=0.9280`, `bin_auroc=0.9852`).
  - `VisA PCB1–4 Anomaly Test` (`n=80`): V2 `0.0625` · V3 `0.0500` · V4 **`0.7375`** (`wf1=0.7585`, `fnr=0.0500`).
  - `External Challenge (single-board n=32)`: V2/V3/V4 binary AUROC **`0.8667`**, AP **`0.9740`**, Recall **`1.000`** (`27/27`, `0` FN); V3 FPR `0.600` (`8/27` exact class) vs V2/V4 FPR `0.800` (`7/27` exact class). `CHAL-21` 2×2 collage missed (`lr_corr=0.5342`).
- **Active Learning Engine**: `backend/src/aegis/engines/active_learning.py` (`auto_labeling_allowed=False`, human approval required, SHA-256 leakage blocker); `15` pending samples saved to `data/active_learning/v4_review_queue.json`.
- **RL Triage Experiment**: `backend/src/aegis/engines/rl_triage.py` (`REINFORCE` contextual bandit, hard safety escalation verified). On `n=1,215` locked test (cost/1,000 boards, lower is better): analytical Bayes optimal **`983.5`** (`1` FN, `10.2%` review) < static band `1,559.7` < fixed `0.50` `2,119.3` < vanilla linear REINFORCE `5,000.0` (collapsed to 100% review — honest negative result).
- **Dedicated PDF Report**: `docs/validation/external_challenge_v4/AEGIS_20_PLUS_INDEPENDENT_REAL_WORLD_PCB_CHALLENGE_AND_ACTIVE_LEARNING_REPORT.pdf` (**21 pages**, `9.64 MB`, all pages visually verified).
- **Verification**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **`112 passed, 1 warning`** (`79.71s`), Frontend `tsc -b && vite build` **`1.14s`**.

## V5 Error Remediation, Sealed 20-Image External Challenge & Constrained RL (`2027-01-01`)
- **Multi-Panel Grid Collage Gate Fixed**: `reliability.py` seam-correlation-drop rule (`multi_panel_grid_collage`); `CHAL-21` rejected (`1/1`), `SEAL-06` rejected (`1/1`), `0/32` CHAL & `0/19` SEAL single-board FPs, `HIST-07` rejected.
- **Active-Learning Audit**: `data/active_learning/v5_reviewed_queue.json` (all 25 documented `CHAL` failures human-audited; `25/25` blocked from training export).
- **Expansion + Sealed Set**: `51` new unique Wikimedia Commons PCB photos (`31` V5 train, `20` unique boards in `sealed_challenge_manifest.json`, zero SHA-256 / `dHash≤4` / board-group overlap).
- **V5 Candidate**: `data/models/pcb_defect_detector_v5.pt` (`SHA-256: 7c8da190060ebda4cb24a5a9c041b54fdce47ee74c5809701a49c045b0bd1207`, `T_roi=0.90`, Weighted CE `ls=0.04`, `6,053` train / `1,965` val crops, `val_macro_f1=0.8990`). **V2/V3/V4 immutable; V3 remains default.**
- **Results (`v3_v4_v5_complete_remediation_results.json`)**:
  - `V3 Clean Test` (`n=1,215`): V3 **`0.8897`** (`mf1=0.8122`) · V4 `0.8667` · V5 `0.8667` (`mf1=0.7954`; **`solder_void=0.929`**, **`insufficient_solder=0.943`**, **`shifted_component=0.879`**).
  - `PCBSPDefect` (`n=1,050`): V3 **`0.9390`** · V4 `0.9276` · V5 `0.9295` (`bin_auroc=0.9903`).
  - `VisA Anomaly` (`n=80`): V3 `0.0500` · V4 `0.7375` · V5 **`0.7625`** (`wf1=0.7910`, `fnr=0.0250`).
  - `CHAL-01..33` (`0%` in V5 train): exact defect match **`8/27 (29.6%)` V3 → `7/27 (25.9%)` V4 → `12/27 (44.4%)` V5** (`7/25` failures resolved, `18/25` open).
  - `SEAL-01..20` (untouched): exact defect match **`2/7 (28.6%)` V3/V4 → `3/7 (42.9%)` V5**, `R=1.000`, `FPR=0.833` (frozen Stage 1 FPN white-bg bottleneck).
- **Constrained Lagrangian RL (`cap≤15%`)**: `1,975.3/1k` (`9` FN, `0%` rev) vs fixed `0.50` `2,448.6` vs static band `1,740.7` vs analytical Bayes optimal **`1,115.2/1k`** (`1` FN, `12.8%` rev).
- **Dedicated V5 PDF Report**: `docs/validation/v5_remediation/AEGIS_V5_COMPLETE_FALSE_POSITIVE_FALSE_NEGATIVE_REMEDIATION_REPORT.pdf` (**26 pages**, `17.65 MB`, all pages visually verified).
- **Verification**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `All checks passed!`, Pytest **`113 passed, 1 warning`** (`130.37s`), Frontend `tsc -b && vite build` **`1.92s`**.


## V6 Milestone Checkpoint — `2027-01-01T17:20+05:30`
- **Recovered** repo at `05d9ed1`, audited `149` Wikimedia hard-normal contact sheets (rejected `V6N-036` schematic), audited & rejected `V6D-01..03`, collected & audited `V6DF-018` (`oxidation`, `CC BY-SA 4.0`).
- **Built** `pcb_unified_manifest_v6.json` (`81` hard normals: `65` train / `16` val) and `v6_sealed_manifest.json` (`19` untouched boards: `18` hard normals + `V6SEAL-19` oxidation). Zero leakage verified by `test_v6_pipeline_guards.py` (`4/4` pass).
- **Trained V6** (`pcb_defect_detector_v6.pt`, `SHA-256: a0d7d274eb21adddd0b04e00186c8e8b03b76fa203ece0d6e2c9fb6f5b357dbb`) using disk-backed fp16 FPN shards (peak RSS `<= 894 MB`), fixing shard-order BatchNorm drift and HN loss collapse.
- **Evaluated V3/V4/V5/V6 across all 8 domains**: VisA pixel AUROC `0.7107→0.9673`, AU-PRO `0.3632→0.7254`, `CHAL` FPR `0.800→0.200` (`4→1` FP), `SEAL` FPR `0.833→0.417` (`10→5` FP, `0` FN), `V6SEAL` FPR `0.833→0.444` (`15→8` FP, `0` FN), `HIST` Recall `0.833→1.000` (caught `HIST-05`).
- **Built & verified archive**: `data/exports/AEGIS_ALL_DATA_AND_INSPECTION_IMAGES.zip` (`845.4 MB`, `13,644` entries, `integrity=OK`, `SHA-256: a2ae313a36e97db2ba0e957a181e0e9cc3dd8fa024ef3e3436218ec8b45d65d3`).
- **Generated PDFs**: `AEGIS_V6_COMPLETE_PRECISION_RECALL_AND_LOCALISATION_REPORT.pdf` (`31` pp., `25.76 MB`) & `AEGIS_COMPLETE_DATA_ARCHIVE_INVENTORY_REPORT.pdf` (`2` pp., `78.2 KB`).
- **Retained V3 as default production baseline** pending expanded real defect datasets to reach `FPR ≤ 5%` and exact defect `≥ 90%`.


## V6.1 Live-vs-Offline Inference Reconciliation — `2027-01-01T17:55+05:30`
- **Root Cause Proven Numerically**:
  1. `services/inspection.py` ran legacy PatchCore (`p55_pcb2_texture_ref`, uncalibrated distance threshold `1.8373`) as the primary live detector, writing PatchCore's `regions`, `region_count`, `anomalous_area_ratio`, `anomaly_score`, `heatmap`, `overlay`, and `mask` directly into the UI (`HIST-01`: `18.8859`, `10` regions; `HIST-05`: `2.1372`, `5` regions).
  2. `_DefectClassifierCache` hard-coded `pcb_defect_detector_v3.pt` (`T_seg=1.0`, `T_roi=0.85`, `thr=0.5677`) instead of `pcb_defect_detector_v6.pt` (`SHA-256: a0d7d274eb21adddd0b04e00186c8e8b03b76fa203ece0d6e2c9fb6f5b357dbb`, `T_seg=0.80`, `T_roi=0.90`, `thr=0.39`).
  3. Partial override only swapped `justification["region_assessments"]` when `ood_detected or not spatial.regions`.
- **Fix Implemented**:
  - Created single authoritative shared pipeline `backend/src/aegis/engines/unified_pipeline.py` (`aegis_unified_v6_1`) used identically by live FastAPI `POST /api/v1/inspections` and offline evaluation/parity tests.
  - Added version-aware, mtime/SHA-256 stale-safe `_DefectClassifierCache` + `Settings.supervised_model_version = "v6"` (all V1–V5 checkpoints preserved intact and selectable via `AEGIS_SUPERVISED_MODEL_VERSION`).
  - Kept legacy PatchCore strictly as supplementary uncalibrated telemetry under `provenance["legacy_patchcore"]`.
  - Added IoU duplicate-region suppression, 5-tier evidence classification, Stage 3 Bayes cost-optimal triage, and full provenance (`model_version`, 64-char SHA-256, Git commit, calibration, policy, image SHA-256).
  - Updated `frontend/src/App.tsx` to display calibrated probability percentages and per-region evidence-tier badges.
- **20-Image Parity Verified**: `backend/tests/test_v6_1_live_offline_parity.py` & `docs/validation/v6_1_reconciliation/v6_1_parity_results.json` — **`20/20 EXACT MATCH`**.
- **PDF Report**: `docs/validation/v6_1_reconciliation/AEGIS_V6_1_LIVE_OFFLINE_INFERENCE_RECONCILIATION_REPORT.pdf` (`2` pages, `892.1 KB`).
