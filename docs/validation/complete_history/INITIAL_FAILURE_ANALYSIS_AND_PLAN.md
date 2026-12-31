# AEGIS — Initial Failure-Analysis Report & Engineering Correction Plan

**Date:** `2026-12-31`  
**Repository Root:** `F:\ENGINEERING PROJECTS\AEGIS` (Branch: `master`, HEAD: `b4e7619`)  
**Scope:** Root-cause audit of all supplied real-world PCB photographs + historical test evidence before model training or architecture changes.

---

## 1. Complete Inventory of Supplied & Previously Tested Real Images

| Image ID | Original Filename | Resolution | SHA-256 (prefix) | Physical Content & Human Reference Annotation | Failures Demonstrated |
|---|---|---|---|---|---|
| `HIST-01` (`img1`) | `img1_media_1798424788818_e1e5d3c0.jpg` | `682×384` | `bfd759822aa6217b` | Macro green thru-hole PCB; user **red circle** (`media_1798732874585`) marks the raised **excess solder / solder bridge blob** spanning two adjacent center pads. | **Cases A, D, E:** Baseline gave `100.0%` area (`18.8859 >= 1.8373`). Overhaul marked 10 generic background patches (`2.67%`) while missing the actual circled metallic solder bridge. |
| `HIST-02` (`img2`) | `img2_media_1798424805120_2983f1c2.jpg` | `680×458` | `7cf3cbbdc25db7f0` | Blue PCB (`U1`, `QE40`, `QE41`, `QE56`); user **two red circles** (`media_1798732885341`) + **yellow arrow**: top-right circle on damaged/reworked **`DV1` SMD component**, bottom-left circle on **dark flux/contamination stain**. | **Cases A, C, D, E:** Baseline gave `98.19%` area (`12.6236`). Overhaul flagged arrow markup (`1.56%`) and `R03` near stain, but `16×16` patch bleed leaked adjacent IC pin boxes (`R02, R04, R06`) and missed `DV1`. |
| `HIST-03` (`img3`) | `img3_media_1798424809727_9e16871f.jpg` | `2000×1333` | `5ac52d6ef01ed6ad` | High-res green PCB with catastrophic **thermal blowout / burnt crater** and exposed substrate/copper center (`R860`/`R861` nearby). | **Cases A, B, D:** Baseline gave `100.0%` area (`19.8859`). Overhaul (`compute_burn_saliency_mask`) localized central burn/copper crater (`3.12%`, `Suspected burn / thermal damage`). |
| `HIST-04` (`img4`) | `img4_media_1798424813070_42d66088.jpg` | `945×1260` | `40cb6449ee9812fd` | Macro green PCB with central **solder void/pinhole** dome AND user **red circle** (`media_1798732895926`) on top-right **rough/irregular solder splash / bridge cluster**. *(Duplicate upload in SQLite: `8121608a...`, score `9.9427`, `100.0%` area.)* | **Cases A, D, E:** Baseline gave `100.0%` (`9.9180` / `9.9427`). Overhaul stopped false `Burn` labels (`0/4`) but highlighted green background traces (`8.44%`), missing the circled solder cluster and center void. |
| `HIST-05` (`img5`) | `img5_media_1798424817008_30d56e03.jpg` | `1404×1070` | `0ae51bedf0aa158b` | Blue `HC-SR04` ultrasonic module on black foam; user **red circle** (`media_1798732904190`) marks **bent `Vcc` header pin** (top-left of `J1`). | **Cases D, E:** Baseline gave `1.50%` (`2.1372 >= 1.8373`). Overhaul marked normal `U2`/SMD regions (`1.87%`, `FAIL`) and **completely missed the bent `Vcc` header pin** because background texture dominated `256×256` features. |
| `HIST-06` | `pZgtFIF7..._8121608aa61a4b468ab94f3db2c944b1.jpg` | `945×1260` | `08fbfdd91595e11e` | Earlier upload matching `HIST-04` view (`9.9427`, `100.0%` baseline in SQLite `8121608aa61a4b468ab94f3db2c944b1`). | Exact `9.943` / `100.0%` reproduction case from diagnostic brief. |
| `HIST-07` | `media_1798529740142_e8eda536.jpg` | `1000×569` | `1b84d47129b6d80f` | Side-by-side comparison collage (`817 Module 4 Channel Isolation`) illustrating **missing screw terminals** (`V2` and `IN3` unpopulated pads). | Baseline gave `16.6008` / `100.0%` on entire collage image. |

*(Plus 4 user-uploaded annotated reference screenshots `media_1798732874585`, `media_1798732885341`, `media_1798732895926`, `media_1798732904190` preserved in original directory.)*

---

## 2. Exact Source-Code Root Causes (Traced Before Modification)

1. **Coarse Unsupervised-Only Feature Matching (`multiscale_texture_v1` + `16×16` Grid on 5 Ref Images):**
   - [features.py](file:///f:/ENGINEERING%20PROJECTS/AEGIS/backend/src/aegis/engines/features.py) computes global Lab/Sobel histograms per `16×16` cell against `p55_pcb2_texture_ref` (only 5 normal full-board `VisA PCB2` photos). Close-up macro PCBs (`HIST-01`, `HIST-04`), blue PCBs (`HIST-02`, `HIST-05`), and dark foam backgrounds trigger distance `6–19` across normal solder mask (`threshold = 1.8373`), drowning out subtle defects (bent `Vcc` pin in `HIST-05`, rough solder in `HIST-04`, center bridge in `HIST-01`).
2. **Letterbox Zero-Masking Dilution + Global Threshold Mask Collapse:**
   - [preprocessing.py](file:///f:/ENGINEERING%20PROJECTS/AEGIS/backend/src/aegis/engines/preprocessing.py) pads with RGB `(114, 114, 114)` (scoring `~0.0`), then `inverse_map_score_map()` crops padding out, leaving 100% of real board pixels `>= 1.8373` -> `anomalous_area_ratio = 1.0`. Already mitigated in [spatial.py](file:///f:/ENGINEERING%20PROJECTS/AEGIS/backend/src/aegis/engines/spatial.py) (`max_plausible_area_ratio=0.35`), yet the underlying `patch_score_map` still ranks green trace borders higher than genuine solder/pin defects on `HIST-01/04/05`.
3. **Lack of Supervised Defect Detector & Classifier:**
   - [anomaly.py](file:///f:/ENGINEERING%20PROJECTS/AEGIS/backend/src/aegis/engines/anomaly.py) has only 1-class unsupervised distance (`padim_lite`, `patchcore_lite`) with zero supervised training on real labelled defect classes (`burn`, `solder_bridge`, `excess_solder`, `insufficient_solder`, `solder_void`, `missing_component`, `shifted_component`, `physical_damage`, `oxidation`, `bent_pin` / trace defects).
4. **Patch-Grid Halo Bleed Around Digital Annotations:**
   - `16×16` / `32×32` patch grids smear digital yellow-arrow edges (`HIST-02`) beyond pixel boundaries into neighbouring normal IC pins (`R02, R04, R06`).
5. **No Permanent Cross-Version Image History Register or UI Browser:**
   - SQLite `inspections` stores single-model runs without linking original baseline vs corrected predictions, human reference annotations, or false-positive/false-negative status.

---

## 3. Engineering Correction Plan

1. **Part A — Real Multi-Source Dataset Curation & Zero-Leakage Splits (`train` / `val` / `test` / `external_domain`):**
   - Extract `VisA_20220922.tar` (`CC BY 4.0`) PCB categories (`pcb1`, `pcb2`, `pcb3`, `pcb4` — normal + anomaly pixel masks).
   - Download & verify public labelled PCB defect datasets:
     - `ParsaVictor/pcb-solder-defect-detection` (9 real-world defect classes: `insufficient_solder`, `excess_solder`, `solder_bridge`, `solder_void`, `missing_component`, `shifted_component`, `burn`, `physical_damage`, `oxidation` + YOLO bounding boxes).
     - `keremberke/pcb-defect-segmentation` (`CC BY 4.0`, pixel segmentation polygons).
   - Run **SHA-256 + perceptual pHash deduplication** against `HIST-01..HIST-07` so zero near-duplicates leak into `train`/`val`.
   - Maintain a permanent non-overlapping diagnostic/regression set (`HIST-01..07` + human-drawn red-circle ROIs).
2. **Part B — Supervised Defect Detector/Classifier + High-Resolution Localisation (`cpu/gtx1650 safe`):**
   - Train a genuine supervised multi-class defect classifier & sliding-window / proposal detector on cropped defect regions + normal negative PCB patches (from VisA PCB1–4 normal boards + annotated non-defect boxes) using frozen/fine-tuned lightweight backbone (`MobileNetV3-Small` / `ResNet18`, calibrated probabilities via validation softmax temperature scaling / cross-entropy on real labelled crops) **alongside** multi-PCB PatchCore/PaDiM anomaly scoring.
   - Generate region-specific **contour / polygon masks** refined by adaptive GrabCut / foreground saliency inside each confirmed defect proposal, with pixel coordinates mapped 1:1 to original resolution, excluding synthetic arrows/circles (`detect_markup_contamination`).
   - Support full Defect Taxonomy (18 categories in `defect_taxonomy.py`), explicit calibrated classification confidence when statistically measured on validation, and honest `"UNCLASSIFIED ANOMALY — HUMAN REVIEW REQUIRED"` fallback when below calibrated threshold.
3. **Part C — Permanent Historical Image Register & Regression Engine:**
   - Store structured JSON + SQLite historical inspection register (`docs/validation/complete_history/image_history_register.json`), preserving untouched originals, human red-circle ROIs, `HIST-01..07` baseline predictions, v2 corrected predictions, FP/FN breakdowns, and verification statuses (`VERIFIED CORRECT`, `PARTIALLY CORRECT`, `INCORRECT`, `UNVERIFIED`, `REVIEW REQUIRED`).
   - Add automated regression tests guaranteeing non-reintroduction of 100% mask collapse and markup false positives.
4. **Part D — Live Application History Integration & Complete PDF Report:**
   - Expose `/api/v1/history/register` and `/api/v1/history/export` endpoints and add an **Inspection History** comparison panel in `frontend/src/App.tsx` (original vs human reference vs baseline vs corrected, FP/FN review, JSON export) without breaking existing tabs.
   - Generate the multi-page report `docs/validation/complete_history/AEGIS_COMPLETE_INDUSTRIAL_IMAGE_INSPECTION_AND_MODEL_VALIDATION_HISTORY.pdf`.
