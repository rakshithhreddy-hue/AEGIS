# AEGIS — Complete Model Version Registry (V1–V6.1)

**Repository**: `https://github.com/rakshithhreddy-hue/AEGIS`  
**Original Remote Hashes (Preserved Before Publish)**:
- `origin/main`: `b4e7619df8c4ce4e44ac35e80aee48332cbefd97`
- `origin/master`: `df8855b62d93cdc12c7fad73fd2d112d40fb94dd`

**Backup References**:
- `refs/heads/backup/pre-publish-main-b4e7619` → `b4e7619df8c4ce4e44ac35e80aee48332cbefd97`
- `refs/heads/backup/pre-publish-master-df8855b` → `df8855b62d93cdc12c7fad73fd2d112d40fb94dd`

---

## Best Model by Evaluation Domain (Do Not Assume Newest Is Best)

| Evaluation Domain | Best Model | Key Measured Score | Runner-Up |
|---|---|---|---|
| `v3_clean_test` (1,215 crops, overall accuracy) | **V3** | `0.8897` acc / `0.8122` macro F1 | V4/V5 (`0.8667`) |
| `pcbsp_locked_test` (1,050 crops, CC BY 4.0) | **V3** | `0.9390` acc / `0.6575` macro F1 | V6 (`0.9324`) |
| `visa_anomaly_locked_test` (80 crops, pixel masks) | **V5** | `0.7625` acc / `0.2979` macro F1 | V4 (`0.7375`) |
| `VisA PCB1–4` pixel localisation (`n=120`) | **V6 / V6.1** | Pixel AUROC `0.9673`, AU-PRO `0.7254`, R `0.900` | V2–V5 shared FPN (`0.7107`) |
| `CHAL-01..33` normal-board FPR (`0%` train) | **V6 / V6.1** | FPR `0.200` (`1/5` FP), AUROC `0.9333` | V3 (`0.600`) |
| `CHAL-01..33` exact defect class match | **V5** | `12/27` (`44.4%`) | V6 (`10/27`, `37.0%`) |
| `SEAL-01..20` normal-board FPR (`0%` train) | **V6 / V6.1** | FPR `0.417` (`5/12` FP), AUROC `0.8571`, `0` FN | V3–V5 (`0.833`) |
| `SEAL-01..20` exact defect class match | **V5** | `3/7` (`42.9%`) | V3/V4 (`2/7`) |
| `V6SEAL-01..19` fresh untouched challenge | **V6 / V6.1** | FPR `0.444` (`8/18` FP), AUROC `0.7222`, `0` FN | V3–V5 (`0.833`) |
| `HIST-01..07` historical user regression | **V6 / V6.1** | Recall `1.000` (`0` FN, caught `HIST-05`), exact `3/6` | V3 (`0.833`, `2/6`) |
| Live-vs-Offline Deterministic Parity (`n=20`) | **V6.1** | **`20/20 EXACT MATCH`** (`aegis_unified_v6_1`) | V3–V6 (diverged via PatchCore) |

---

## Version Inventory (V1–V6.1)

### `aegis-v1` — Baseline Patch-MLP Classifier (Preserved)
- **Git Commit**: `b4e7619df8c4ce4e44ac35e80aee48332cbefd97`
- **Checkpoint**: `pcb_defect_classifier_v1.pt` (trained `2026-12-31`, `808,597` bytes)
- **SHA-256**: `8fcba876371e7fa0f915817977280954cb6171d1ca2e1b6b476f7fe52a64bdff`
- **Architecture**: Dense MobileNetV3-Small stride 8+16+32 pyramid + calibrated MLP (`384 px`, `T=1.55`, `thr=0.4018`)
- **Data**: `6,772` train / `3,133` val patches
- **Performance**: `val_macro_f1 = 0.4436` (Youden J `0.6564`)
- **Known Limitations**: Weak semantic separation on rare classes; superseded by two-stage FPN+ROI architecture.

### `aegis-v2` — Two-Stage FPN + 128×128 ROI Detector
- **Git Commit**: `6dbaa3b`
- **Checkpoint**: `pcb_defect_detector_v2.pt` (`6,672,795` bytes)
- **SHA-256**: `dd68448b80ed5e11b1e3f2c96149657e1c5c6fa56d35d27d64c1f9eb66220968`
- **Architecture**: 4-scale MobileNetV3-Small FPN (`512→128 px`, `T_seg=1.0`, `thr=0.5677`) + fine-tuned MobileNetV3-Small ROI (`128 px`, `T_roi=1.05`)
- **Data**: `pcb_unified_manifest_v2.json` (`1,008` train / `425` val seg images; `3,840` train / `1,569` val ROI crops)
- **Performance**: `val_macro_f1 = 0.7984`, `val_pixel_dice = 0.5085`
- **Known Limitations**: Includes `214` synthetic black-cutout images in `zurab_bga` causing `solder_bridge→oxidation` bias; Stage 1 FPN high white-bg FPR.
- **Report**: `docs/validation/complete_history/AEGIS_COMPLETE_INDUSTRIAL_IMAGE_INSPECTION_AND_MODEL_VALIDATION_HISTORY.pdf`

### `aegis-v3` — Clean Retrained Production Baseline
- **Git Commit**: `55aef5d`
- **Checkpoint**: `pcb_defect_detector_v3.pt` (`6,672,795` bytes)
- **SHA-256**: `50dc450f7d0d7593e3f8f50d372bd3c7a884be6bd423b3200d308a1f0fa83aa1`
- **Architecture**: Reuses V2 Stage 1 FPN + clean retrained Stage 2 ROI (`T_roi=0.85`, `veto=0.65`)
- **Data**: `pcb_unified_manifest_v3.json` (`4,493` train / `1,890` val crops; adds `PCBSPDefect`, quarantines `214` synthetic cutouts)
- **Best On**: `v3_clean_test` (`0.8897` acc, `0.8122` macro F1), `PCBSPDefect` (`0.9390` acc)
- **Known Limitations**: Reused V2 Stage 1 FPN drives `0.60–0.83` external normal FPR and missed `HIST-05` bent pin (`p=0.2319`).
- **Report**: `docs/validation/complete_history/AEGIS_V3_ERROR_REMEDIATION_AND_VALIDATION_REPORT.pdf`

### `aegis-v4` — Focal-Loss Candidate + 33-Image External Challenge
- **Git Commit**: `1f9f217`
- **Checkpoint**: `pcb_defect_detector_v4.pt` (`6,672,795` bytes)
- **SHA-256**: `9ebfc5af99471e8f871543d2e1120858a698ac9f0c8846a7d2ec3f255889ade3`
- **Architecture**: Reuses V2 Stage 1 FPN + Focal CE Stage 2 ROI (`gamma=1.5`, `T_roi=1.15`)
- **Data**: `pcb_unified_manifest_v4.json` (`5,485` train / `1,970` val crops)
- **Performance**: `val_macro_f1 = 0.8911`, `VisA` anomaly `0.7375` (up from V3 `0.0500`)
- **Known Limitations**: Frozen V2 Stage 1 FPN (`CHAL` FPR `0.800`, `SEAL` FPR `0.833`).
- **Report**: `docs/validation/external_challenge_v4/AEGIS_20_PLUS_INDEPENDENT_REAL_WORLD_PCB_CHALLENGE_AND_ACTIVE_LEARNING_REPORT.pdf`

### `aegis-v5` — Error Remediation, Grid Collage Gate & Sealed Challenge
- **Git Commit**: `05d9ed1`
- **Checkpoint**: `pcb_defect_detector_v5.pt` (`6,672,795` bytes)
- **SHA-256**: `7c8da190060ebda4cb24a5a9c041b54fdce47ee74c5809701a49c045b0bd1207`
- **Architecture**: Reuses V2 Stage 1 FPN + Weighted CE Stage 2 ROI (`ls=0.04`, `T_roi=0.90`)
- **Data**: `pcb_unified_manifest_v5.json` (`6,053` train / `1,965` val crops; adds `31` Wikimedia train images)
- **Best On**: `VisA` anomalies (`0.7625`), `CHAL` exact (`12/27`), `SEAL` exact (`3/7`)
- **Known Limitations**: Frozen V2 Stage 1 FPN (`CHAL` FPR `0.800`, `SEAL` FPR `0.833`).
- **Report**: `docs/validation/v5_remediation/AEGIS_V5_COMPLETE_FALSE_POSITIVE_FALSE_NEGATIVE_REMEDIATION_REPORT.pdf` (`26` pp.)

### `aegis-v6` — Retrained Hard-Negative Stage 1 FPN & Fresh V6SEAL
- **Git Commit**: `905781f`
- **Checkpoint**: `pcb_defect_detector_v6.pt` (`6,672,795` bytes)
- **SHA-256**: `a0d7d274eb21adddd0b04e00186c8e8b03b76fa203ece0d6e2c9fb6f5b357dbb`
- **Architecture**: **Retrained from scratch** Stage 1 FPN (`T_seg=0.80`, `thr=0.39`) + hard-normal Stage 2 ROI (`T_roi=0.90`, `veto=0.475`)
- **Data**: `pcb_unified_manifest_v6.json` (`1,146` train / `351` val unique seg images incl. `81` audited Wikimedia hard normals; `6,647` train / `2,015` val ROI crops)
- **Best On**: `VisA` pixel AUROC (`0.9673`, AU-PRO `0.7254`), `CHAL` FPR (`0.200`), `SEAL` FPR (`0.417`), `V6SEAL` FPR (`0.444`), `HIST` Recall (`1.000`), `solder_void` (`0.966`), `burn` (`0.727`), `insufficient_solder` (`0.946`)
- **Known Limitations**: External normal FPR (`0.20–0.44`) above `<=5%` target; exact external defect class naming `<90%`.
- **Reports**:
  - `docs/validation/v6_milestone/AEGIS_V6_COMPLETE_PRECISION_RECALL_AND_LOCALISATION_REPORT.pdf` (`31` pp.)
  - `docs/validation/v6_milestone/AEGIS_COMPLETE_DATA_ARCHIVE_INVENTORY_REPORT.pdf` (`2` pp.)

### `aegis-v6.1` — Authoritative Live/Offline Inference Reconciliation
- **Git Commit**: `b55df29`
- **Checkpoint**: Uses `pcb_defect_detector_v6.pt` (`a0d7d274eb21adddd0b04e00186c8e8b03b76fa203ece0d6e2c9fb6f5b357dbb`) by default; all V1–V5 selectable via `AEGIS_SUPERVISED_MODEL_VERSION`
- **Pipeline**: `aegis_unified_v6_1` (`backend/src/aegis/engines/unified_pipeline.py`) — single authoritative path for live API & offline benchmarks, 5-tier evidence separation, IoU duplicate suppression, Stage 3 Bayes cost-optimal triage
- **Best On**: Live-vs-offline deterministic parity (**`20/20 EXACT MATCH`**)
- **Report**: `docs/validation/v6_1_reconciliation/AEGIS_V6_1_LIVE_OFFLINE_INFERENCE_RECONCILIATION_REPORT.pdf` (`2` pp.)

---

## Restoring Any Historical Version
```powershell
git checkout aegis-v6.1   # or aegis-v1, aegis-v2, aegis-v3, aegis-v4, aegis-v5, aegis-v6
# Select a specific supervised checkpoint at runtime:
$env:AEGIS_SUPERVISED_MODEL_VERSION="v3"
```

## Dataset Licences & Redistribution
- **VisA** (`CC BY 4.0`, Amazon Science), **PCBSPDefect** (`CC BY 4.0`, Zenodo `23307359`), **keremberke** (`CC BY 4.0`), **Wikimedia Commons** (`CC0` / `PD` / `CC BY` / `CC BY-SA`).
- **ParsaVictor** (HF `license:other`): local research review only; obtain directly from upstream HuggingFace repo.
- **HIST-01..07**: local user-submitted diagnostic photographs (retained locally).
- Complete local archive: `data/exports/AEGIS_ALL_DATA_AND_INSPECTION_IMAGES.zip` (`845.4 MB`, `13,644` entries, `SHA-256: a2ae313a36e97db2ba0e957a181e0e9cc3dd8fa024ef3e3436218ec8b45d65d3`).
