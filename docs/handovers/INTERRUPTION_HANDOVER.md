# AEGIS — Self-Contained Milestone Handover (V6 Complete)

**Last Updated**: `2027-01-01T17:20+05:30`
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`
**Branch**: `master` | **Base Commit**: `05d9ed1` (V5 remediation; V6 local commit follows)
**GitHub Remote**: `https://github.com/rakshithhreddy-hue/AEGIS.git` (do NOT push without explicit user authorisation)
**Preserved Working-Tree Items**: `AEGIS/`, `data/`, `frontend/.gitignore`, `docs/analysis/`, `docs/evidence/e2e/*.png`, `docs/validation/five_image_independent_validation/`, historical PDFs/models untouched.

## Completed This Milestone (AEGIS V6 — Retrained Hard-Negative Stage 1 FPN, Fresh V6SEAL Challenge, Archive & Reports)
- **Recovered & Fixed V6 Dataset Preparation**:
  - Audited `149` hard-normal Wikimedia photographs via contact sheets (`hard_normal_1_50.jpg`, `51_100.jpg`, `101_149.jpg`) and rejected `V6N-036` (schematic background).
  - Visually audited & rejected all 3 `task-413` defect downloads (`V6D-01..03`, incl. `V6D-03` soldier false hit!).
  - Ran filtered Wikimedia defect collector (`collect_v6_real_defects.py`), audited `defects_1_23.jpg`, kept verified real corroded HDD controller PCB **`V6DF-018`** (`CC BY-SA 4.0`, Hans Haase) strictly inside **`V6SEAL-19`** (zero training/val/calibration!). Further Wikimedia queries hit HTTP 429 rate-limiting.
  - Built `data/datasets/pcb_unified_manifest_v6.json` (`81` hard normals: `65` train / `16` val) and `data/datasets/v6_sealed_challenge/v6_sealed_manifest.json` (`19` untouched boards: `18` diverse hard normals + `1` real oxidation defect `V6SEAL-19`). Zero SHA-256 / dHash / board-group leakage (`test_v6_pipeline_guards.py`).
- **Root-Cause Fixes in Stage 1 V6 Training (`scripts/train_and_eval_v6.py`)**:
  - Replaced high-RAM tensor cache with **disk-backed fp16 FPN feature shards** (`.cache/v6_fpn_shards/`), keeping peak RSS **`<= 894 MB`** on `7.83 GB` host.
  - Fixed two training-collapse bugs caught during live epoch monitoring: (1) deterministic balanced shuffling before sharding so BatchNorm sees mixed defect/normal/hard-normal batches, and (2) balanced loss (`pos_w=10.0`, `dice=1.10`, image-level top-k BCE `0.35`, gentle HN peak penalty `0.35`) replacing collapsing `8.8x` penalty.
- **Immutable Checkpoints (All Preserved; V3 Remains Default)**:
  - V2: `data/models/pcb_defect_detector_v2.pt` (`SHA-256: dd68448b80ed5e11b1e3f2c96149657e1c5c6fa56d35d27d64c1f9eb66220968`)
  - V3 (**default**): `data/models/pcb_defect_detector_v3.pt` (`SHA-256: 50dc450f7d0d7593e3f8f50d372bd3c7a884be6bd423b3200d308a1f0fa83aa1`, `T_roi=0.85`)
  - V4 (candidate): `data/models/pcb_defect_detector_v4.pt` (`SHA-256: 9ebfc5af99471e8f871543d2e1120858a698ac9f0c8846a7d2ec3f255889ade3`, `T_roi=1.15`)
  - V5 (candidate): `data/models/pcb_defect_detector_v5.pt` (`SHA-256: 7c8da190060ebda4cb24a5a9c041b54fdce47ee74c5809701a49c045b0bd1207`, `T_roi=0.90`, `val_macro_f1=0.8990`)
  - **V6 (candidate)**: `data/models/pcb_defect_detector_v6.pt` (`SHA-256: a0d7d274eb21adddd0b04e00186c8e8b03b76fa203ece0d6e2c9fb6f5b357dbb`, `T_seg=0.80`, `S1_thr=0.39`, `T_roi=0.90`, `veto=0.475`, `S2_val_mf1=0.8939`, `6,647` train / `2,015` val crops).
- **Verified Multi-Domain Results (`docs/validation/v6_milestone/v6_complete_evaluation_results.json`)**:
  - `VisA PCB1–4 Pixel Localisation` (`n=120`): Old FPN → **NEW V6 FPN**: Img AUROC `0.7253 → 0.9233`, Img Recall `0.267 → 0.900`, Pixel AUROC `0.7107 → 0.9673`, Pixel AP `0.0995 → 0.2624`, AU-PRO `0.3632 → 0.7254`, IoU/Dice `0.0486/0.0764 → 0.1278/0.2035`.
  - `HIST-01..07`: Recall `0.833 → 1.000` (**`0` FN**; caught `HIST-05` bent pin!), exact `2/6 → 3/6`.
  - `CHAL-01..33` (`0%` train): AUROC `0.8667 → 0.9333`, FPR `0.600 (V3) / 0.800 (V4/V5) → 0.200 (V6)` (`4→1` FP!), Recall `0.963` (`26/27`), exact `10/27`.
  - `SEAL-01..20` (`0%` train): AUROC `0.5000 → 0.8571`, FPR `0.833 → 0.417` (`10→5` FP!), Recall **`1.000` (`0` FN)**, exact `1/7`.
  - `V6SEAL-01..19` (fresh untouched): AUROC `0.4444 → 0.7222`, FPR `0.833 → 0.444` (`15→8` FP!), Recall **`1.000` (`0` FN)**.
  - `V3 Clean Test` (`n=1,215`): V3 `0.8897 (0.812)` · V5 `0.8667 (0.795)` · V6 `0.8626 (0.801; burn=0.727, solder_void=0.966, insuf=0.946, bridge=0.900)`.
  - `PCBSPDefect Locked Test` (`n=1,050`): V3 `0.9390` · V5 `0.9295` · V6 `0.9324`.
  - `VisA Anomaly Test` (`n=80`): V3 `0.0500` · V4 `0.7375` · V5 `0.7625` · V6 `0.7000`.
  - **Stage 3 Bayes cost-optimal triage**: `1,374.5/1k`, **`2` escaped FN (`0.24%`)**, `13.5%` review rate (vs Fixed `0.50`: `3,559.7/1k`, `28` FN).
  - **Ablation**: `V6-B` (new FPN + V6 ROI) beat `V6-A` (new FPN + V5 ROI) on `CHAL` exact (`10` vs `9`) while matching TP/FN/FP/TN on `CHAL`, `SEAL`, and `V6SEAL`.
- **Complete Local Data Archive (Verified)**:
  - ZIP: `F:\ENGINEERING PROJECTS\AEGIS\data\exports\AEGIS_ALL_DATA_AND_INSPECTION_IMAGES.zip` (`845.4 MB`, `13,644` entries, `integrity=OK`, `SHA-256: a2ae313a36e97db2ba0e957a181e0e9cc3dd8fa024ef3e3436218ec8b45d65d3`)
  - Extracted Gallery: `F:\ENGINEERING PROJECTS\AEGIS\data\exports\AEGIS_ALL_DATA_AND_INSPECTION_IMAGES\index.html` (`13,362` catalogued files incl. FP/FN error galleries, CSV/JSON/SHA-256/licences).
- **PDF Reports**:
  - `docs/validation/v6_milestone/AEGIS_V6_COMPLETE_PRECISION_RECALL_AND_LOCALISATION_REPORT.pdf` (**31 pages**, `25.76 MB`)
  - `docs/validation/v6_milestone/AEGIS_COMPLETE_DATA_ARCHIVE_INVENTORY_REPORT.pdf` (**2 pages**, `78.2 KB`)

## Next Engineering Milestone
1. Expand licensed real-world **defective** PCB sources (non-Wikimedia: EPID Zenodo record, additional open-license industrial defect datasets) covering burnt, corroded, capacitor-plague, tombstoned, solder-bridge, and macro cold-solder defects.
2. Retrain V7 Stage 1 + Stage 2 with expanded real defects + studio hard normals to drive external normal FPR **`0.20–0.44 → ≤ 5%`** and exact defect classification **`→ ≥ 90%`**.
3. Keep `V3` as default production baseline until a candidate beats `V3` reliably across **both** locked crop benchmarks and external full-board FPR/exact-class targets; keep analytical Bayes cost-optimal triage as default decision policy.

## Release Decision
- **Academic / Research**: **GO**
- **Supervised Local Windows Pilot**: **CONDITIONAL GO**
- **Unattended Production (98%)**: **NO-GO**
