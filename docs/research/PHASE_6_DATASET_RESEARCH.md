# AEGIS — Phase 6 Industrial Dataset Research

**Date**: `2026-12-20`
**Project**: AEGIS — Spatial Intelligence (`F:\ENGINEERING PROJECTS\AEGIS`)
**Host**: `7.83 GB` RAM total (`0.99 GB` free), `180.90 GB` free on `F:`

## Objective
Evaluate credible public industrial anomaly detection datasets for reproducible benchmarking of AEGIS (`AEGIS-REQ-13`) while strictly respecting dataset licenses and never auto-downloading restricted data without explicit user approval.

## Candidate Datasets Investigated

1. **MVTec AD** (Bergmann et al., CVPR 2019 — `https://www.mvtec.com/company/research/datasets/mvtec-ad`)
   - **Categories**: 15 (10 objects, 5 textures).
   - **Images**: 5,354 high-resolution RGB images (3,629 train normal, 1,725 test normal/anomaly).
   - **Annotations**: Pixel-precise binary ground-truth masks for all test anomalies.
   - **Size**: ~4.9 GB full; single category ~100–400 MB.
   - **Evaluation protocol**: Image AUROC, Pixel AUROC, AU-PRO (up to FPR=0.30).
   - **License**: **CC BY-NC-SA 4.0** (non-commercial research/educational use only; commercial use requires separate permission).
   - **Limitations**: Controlled studio lighting, aligned objects, mostly textural/structural (not logical).

2. **VisA** (Zou et al., ECCV 2022 — `https://github.com/amazon-science/spot-diff`)
   - **Categories**: 12 (PCB, capsules, candles, macaron, etc. — multi-instance & complex layouts).
   - **Images**: 10,821 images (9,621 normal, 1,200 anomalous).
   - **Annotations**: Pixel-level segmentation masks for anomalies.
   - **Size**: ~1.5–2.0 GB full; single category ~80–200 MB.
   - **License**: **CC BY 4.0** (check repository README & upstream terms before commercial deployment).
   - **Limitations**: Larger class imbalance; multi-instance scenes challenge aligned-patch models like PaDiM.

3. **MVTec LOCO AD** (Bergmann et al., IJCV 2022 — `https://www.mvtec.com/company/research/datasets/mvtec-loco`)
   - **Categories**: 5 industrial assemblies (breakfast box, juice bottle, pushpins, screw bag, splicing connectors).
   - **Images**: 3,644 images.
   - **Annotations**: Pixel masks + explicit separation of **structural** vs **logical** anomalies.
   - **Size**: ~2.7 GB full.
   - **License**: **CC BY-NC-SA 4.0** (non-commercial research only).
   - **Limitations**: Logical anomalies cannot be reliably solved by local texture patch detectors alone.

4. **MVTec AD 2** (Heckler et al., 2025 — `https://www.mvtec.com/company/research/datasets/mvtec-ad-2`)
   - **Focus**: Harder industrial conditions — transparent/reflective surfaces, variable lighting, multi-view, overlapping objects.
   - **License**: Research/non-commercial terms (verify official page before use).
   - **Limitations**: Significantly more demanding; larger download and heavier compute.

5. **Real-IAD** (Wang et al., CVPR 2024 — `https://realiad4ad.github.io/Real-IAD/`)
   - **Categories**: 30 industrial objects, multi-view captures (~150k images full).
   - **License**: Research/non-commercial terms (verify official access form before download).
   - **Limitations**: Full dataset is far too large for an 8 GB RAM local laptop benchmark.

## AEGIS Policy
- **No automatic downloads** of restricted or non-commercial datasets.
- All user-supplied datasets must reside inside `F:\ENGINEERING PROJECTS\AEGIS\data\datasets\`.
- Run `scripts/run_benchmark.py --dataset <path> --output <json> --csv <csv>` to produce reproducible, honest image-level and pixel-level reports.
- Synthetic software-test results must always remain clearly separated from real industrial benchmark results.
