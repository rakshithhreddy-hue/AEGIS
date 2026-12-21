# AEGIS — Phase 14 Report: Overlap-Aware Tiling Investigation (VisA PCB1)

- **Date**: `2026-12-21`
- **Dataset**: VisA `pcb1` (`data/datasets/visa_pcb1/`, CC BY 4.0; `train/normal` fit + `val` evaluation **ONLY**)
- **Held-Out `test` Split**: **NOT touched / NOT evaluated** (experiment rejected at validation gate).
- **Script & Data**: `scripts/phase14_tiling_val_experiment.py`, `data/reports/phase14_tiling_val_experiment.json`
- **Config Tested**: `patchcore_lite` + `mobilenet_v3_small_v1`, `tile_size=512`, `overlap=0.25`, `tile_target_size=256`, `tile_grid_size=16`, `max_memory_patches=4096` (`12.0` tiles/image avg; fitted on `120` subsampled normal tiles, `27.67s`).

## Validation Comparison (`val`, `n=40`, `20` pixel masks)

| Metric | Phase 13 Baseline (`512px/g32/b4096`) | Phase 14 Tiling (`512t/0.25o`) | Change |
|---|---:|---:|---|
| **Image AUROC** | **`0.9650`** | `0.8275` | **`-0.1375` (REGRESSION)** |
| **Image AP** | **`0.9515`** | `0.8437` | **`-0.1078` (REGRESSION)** |
| **Image P / R / F1** | **`0.95 / 0.95 / 0.95`** | `0.63 / 0.95 / 0.76` | **Severe precision drop** |
| **Image FPR** | **`0.0500`** | `0.5500` | **`+0.5000` (11× worse)** |
| **Pixel AUROC** | `0.9471` | **`0.9538`** | `+0.0067` |
| **Pixel AP** | `0.0764` | **`0.0947`** | **`+0.0183` (+24.0%)** |
| **AU-PRO** | `0.8175` | **`0.8415`** | **`+0.0240`** |
| **Mean Pixel IoU** | `0.0583` | **`0.0692`** | **`+0.0109` (+18.7%)** |
| **Mean Pixel Dice** | `0.1027` | **`0.1223`** | **`+0.0196` (+19.1%)** |
| **Mean Latency** | **`105.63 ms`** | `426.96 ms` | **`4.04×` slower** |
| **Process RSS** | **`420.8 MB`** | `529.3 MB` | **`+108.5 MB` (+25.8%)** |

## Decision: REJECT Standalone Tiling (Preserve Phase 13 Baseline)
- **Why pixel metrics improved**: Higher effective patch density from 12 overlapping `512px` tiles directly addresses the tiny-defect (`<0.2%`) resolution bottleneck.
- **Why image-level detection failed**: A single global `4096`-patch memory bank across 120 tiles loses spatial context across PCB regions, and taking `0.7*max + 0.3*p95` over the stitched full-res map amplifies boundary/edge false positives (`FPR 0.05 → 0.55`).
- **Resource cost**: `4.04×` higher latency (`427 ms/image`) and `+108.5 MB` RSS (`529.3 MB`).
- **Outcome**: Phase 13 (`0e05bf5`) remains the verified production baseline. Held-out `test` was **not** evaluated with the rejected configuration.

## Recommended Follow-Up (Phase 15 Candidate)
A **two-stage / hybrid** architecture: use Phase 13's full-image detector (`Image AUROC 0.9978`, `FPR 0.0000`, `105.6 ms`) for image-level gating, and invoke overlap-aware tiling **only** for fine-grained localisation on images flagged as anomalous.
