# AEGIS — Real Industrial Benchmark Report: VisA PCB1

- **Date**: `2026-12-20`
- **Dataset**: **VisA — `pcb1` category**
- **Archive**: `F:\ENGINEERING PROJECTS\AEGIS\data\datasets\VisA_20220922.tar` (`1,929,840,640 bytes`)
- **Archive SHA-256**: `2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362`
- **Official Source**: `https://amazon-visual-anomaly.s3.us-west-2.amazonaws.com/VisA_20220922.tar`
- **Registry**: `https://registry.opendata.aws/visa/` | **Repo**: `https://github.com/amazon-science/spot-diff`
- **License Verified Inside Archive (`LICENSE-DATASET`)**: **Creative Commons Attribution 4.0 International (CC BY 4.0)**
- **Citation**: Zou, Y., Jeong, J., Pemula, L., Zhang, D., & Dabeer, O. (2022). *SPot-the-Difference Self-Supervised Pre-training for Anomaly Detection and Segmentation.* ECCV 2022.

## Extraction & Integrity Audit
- Raw extracted to `data/datasets/visa_pcb1_raw/` (`1,207` files, `297,668,810 bytes`; original tar preserved intact).
- Official `split_csv/1cls.csv` totals for `pcb1`: `904` train normal, `100` test normal, `100` test anomaly.
- Disjoint AEGIS subset (`data/datasets/visa_pcb1/`):
  - `train`: `40` normal
  - `val` (threshold selection only): `20` normal + `20` anomaly (`20` pixel masks)
  - `test` (held-out): `30` normal + `30` anomaly (`30` pixel masks)
- Integrity: `0` missing masks, `0` dimension mismatches, `0` corrupt images, `0` duplicates, `0` cross-split leakage hashes.

## Real Held-Out `test` Results (`n = 60`: 30 normal, 30 anomaly; `30` pixel masks)

| Metric | `multiscale_texture_v1` + `patchcore_lite` | `mobilenet_v3_small_v1` + `patchcore_lite` |
|---|---|---|
| Val AUROC / AP (`n=40`) | `0.8400 / 0.8702` | **`1.0000 / 1.0000`** |
| Val-selected Youden Threshold | `2.5897` (uncalibrated) | `9.8972` (uncalibrated) |
| **Test Image AUROC** | `0.6833` | **`1.0000`** |
| **Test Image AP** | `0.7297` | **`1.0000`** |
| **Test Precision / Recall / F1** | `0.5610 / 0.7667 / 0.6479` | **`1.0000 / 0.7667 / 0.8679`** |
| **Test FPR / FNR** | `0.6000 / 0.2333` | **`0.0000 / 0.2333`** |
| **Test Pixel AUROC** (`n=30`) | `0.8923` | `0.8792` |
| **Test Pixel AP** (`n=30`) | `0.2072` | `0.1241` |
| **Test AU-PRO** (`n=30`, FPR≤0.30) | `0.6305` | `0.5839` |
| **Test Pixel IoU / Dice** | `0.1530 / 0.1796` | `0.0247 / 0.0411` |
| **Mean CPU Latency** | `69.26 ms` | **`25.30 ms`** |
| **Process RSS** | `139.6 MB` | `402.5 MB` |

## Key Engineering Findings & Honest Limitations
1. **Image-level breakthrough**: `mobilenet_v3_small_v1` achieved **`1.0000` AUROC / `1.0000` AP / `0.0000` FPR** on held-out VisA PCB1 at `25.3 ms` CPU latency (2.7× faster than the handcrafted baseline) while fitting in `402.5 MB` RSS.
2. **Threshold shift on held-out test**: Youden J chosen on `val` (`9.8972`) yielded `0% FPR` and `76.7% Recall` on `test` (`7` false negatives), confirming why real validation sets and conservative recall-focused thresholds matter.
3. **Coarse pixel localization**: Low pixel IoU/Dice (`0.02–0.15`) at the image-level threshold reflects the coarse `16×16` grid at `256px` resolution relative to tiny PCB1 defects. Higher-resolution input (`512px` / `grid_size=32` / overlap-aware tiling) is the clearest localization upgrade.
4. **Subset scope**: Evaluated on a CPU-friendly subset (`40` train / `40` val / `60` test) of one VisA category (`pcb1`). Full 12-category results and `resnet18_v1` comparison are not yet run.
5. **Artifacts**: JSON/CSV reports saved locally under `data/reports/visa_pcb1_*.{json,csv}` (gitignored; not pushed).
