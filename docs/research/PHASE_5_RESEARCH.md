# AEGIS — Phase 5 Industrial Anomaly Detection Research

**Date**: `2026-12-20`
**Project**: AEGIS — Spatial Intelligence (`F:\ENGINEERING PROJECTS\AEGIS`)
**Host Constraint**: i7-10750H CPU, `7.83 GB` RAM total (`~0.9–1.5 GB` free), GTX 1650 Max-Q `4 GB` VRAM (CPU-first required).

## 1. Benchmark Datasets & Licensing

| Dataset | Focus | Masks | Typical Size | License Notes | AEGIS Suitability |
|---|---|---|---|---|---|
| **MVTec AD** (Bergmann et al., CVPR 2019) | 15 texture/object categories, surface & structural defects | Pixel binary masks | ~4.9 GB full; single category ~100–400 MB | **CC BY-NC-SA 4.0** (non-commercial research only) | Best single-category subset target for academic validation once user accepts license. |
| **VisA** (Zou et al., ECCV 2022) | 12 complex multi-instance & industrial PCB/capsule categories | Pixel binary masks | ~1.5–2 GB full; single category ~80–200 MB | Research license (verify terms per category before commercial use) | Strong complement to MVTec AD for multi-object & small-defect sensitivity. |
| **MVTec LOCO AD** (Bergmann et al., IJCV 2022) | Structural **and** logical anomalies (wrong count, missing parts, incorrect arrangement) | Pixel masks + logical labels | ~2.7 GB full | **CC BY-NC-SA 4.0** (non-commercial research only) | Essential benchmark for evaluating `AEGIS-REQ-14` separately from texture detectors. |

> **Important**: None of these datasets are bundled inside AEGIS. Users must place permitted subsets inside `F:\ENGINEERING PROJECTS\AEGIS\data\datasets\` and register them via the `Datasets` tab or `scripts/run_benchmark.py`. Missing ground-truth masks are never treated as normal images.

## 2. Method Comparison Matrix

| Method | Core Approach | Target Problem | Strengths | Limitations | Est. CPU RAM | AEGIS Fit |
|---|---|---|---|---|---|---|
| **MultiScale Texture + PaDiM-Lite / PatchCore-Lite** *(Current Baseline)* | Handcrafted Lab/Sobel/Laplacian patches + Mahalanobis / k-NN | Surface & texture defects | Zero download, deterministic, <50 MB RSS, fast CPU | Weak on semantic/subtle or logical anomalies | ~100 MB | **VERIFIED** (guaranteed fallback) |
| **MobileNetV3-Small + PatchCore-Lite** *(Current Neural)* | Pretrained ImageNet mid-layer features (64-d proj) + coreset k-NN | Texture & object anomalies | `9.83 MB` weights, **19.6ms warm CPU**, `+272.6 MB` RSS | Lower representation depth than WRN50/DINOv2 | ~390 MB | **VERIFIED** on CPU |
| **PaDiM** (Defard et al., ICPR 2021) | Per-patch multivariate Gaussian over ResNet/WRN features | Aligned object/texture defects | Simple, fast inference, probabilistic distance per patch | Weak under pose shift; covariance RAM scales $O(C^2)$ | 0.5–1.5 GB | `padim_lite` implemented; ResNet18 deferred at <2 GB free RAM |
| **PatchCore** (Roth et al., CVPR 2022) | Locally aware patch memory bank + greedy coreset k-NN | Fine-grained structural/texture defects | Top MVTec AD AUROC; strong small-defect localization | Large memory bank if unprojected; slower k-NN on CPU | 0.5–2+ GB | `patchcore_lite` implemented with projection |
| **EfficientAD** (Batzner et al., WACV 2024) | Student-teacher distillation + global autoencoder | **Both** structural & logical anomalies | Very fast inference; handles some logical errors via AE | Requires training PDN student + AE + ImageNet penalty set | 1–2 GB train | High future value once real dataset + RAM headroom available |
| **FastFlow** (Yu et al., 2021) | 2D normalizing flows on CNN/ViT features | Surface/object anomalies | End-to-end density estimation | Sensitive to hyperparameters; training heavier on CPU | 1–2 GB | Medium priority |
| **Reverse Distillation** (Deng & Li, CVPR 2022) | One-class bottleneck embedding + reverse decoder | Texture & structural anomalies | Strong pixel AUROC/PRO | Requires decoder training per category | 1–2 GB | Medium priority |
| **WinCLIP / AnomalyCLIP** (CVPR 2023 / ICLR 2024) | CLIP vision-language zero-/few-shot prompt scoring | Open-world / unseen categories | Zero-shot & few-shot without target training | ViT-B/16 weights ~350–600 MB; slow on CPU; prompt sensitivity | 1.5–3 GB | **Resource-blocked** at `1.24 GB` free RAM (`AEGIS-REQ-15`) |
| **DINOv2** (Oquab et al., 2023) | Self-supervised ViT patch tokens | Semantic/cross-domain features | Excellent zero-shot dense correspondence | `dinov2-vits14` is ~85 MB weights; ViT inference slow on CPU | 0.8–1.5 GB | Candidate once free RAM > 2 GB |
| **Structural Component Checker** *(Phase 5 Experimental)* | Connected-component count, area ratio, centroid & aspect check against normal references | Missing, extra, or displaced components | Tiny footprint (<20 MB), deterministic, interpretable | Assumes controlled camera/foreground segmentation; not semantic reasoning | <50 MB | **EXPERIMENTAL** (`engines/structural.py`) |

## 3. Structural vs Logical Anomalies (`AEGIS-REQ-14`)

- **Structural anomalies**: Missing components, extra components, displaced parts, broken geometry, unexpected aspect ratios.
- **Logical anomalies**: Semantically invalid combinations, wrong ordering, violated category-specific business rules (e.g., wrong cable plugged into port A instead of port B).
- **AEGIS architectural decision**: Never claim texture patch distances solve logical anomalies. Implement an explicit, **EXPERIMENTAL** `structural.py` module for foreground component-layout checks (count, area, centroid displacement, bounding-box aspect ratio), evaluated independently from texture detectors.

## 4. Zero-Shot & Open-World Decision (`AEGIS-REQ-15`)

- At `1.24 GB` free RAM on a CPU-first host, downloading CLIP / WinCLIP / AnomalyCLIP (~350–600 MB weights, 1.5–3 GB runtime RSS) risks OOM crashes.
- **Decision**: Keep `AEGIS-REQ-15` honestly documented as **resource-blocked / NOT STARTED** until hardware headroom allows, while preserving the pluggable `FeatureExtractor` interface in `backend/src/aegis/engines/features.py` so DINOv2-Small or CLIP adapters can drop in cleanly later.

## 5. Immediate Phase 5 Implementation Plan
1. Add **AU-PRO** (`pro_auc`) and **Pixel AP** (`pixel_ap`) to `backend/src/aegis/engines/evaluation.py` and **CSV report export** to `scripts/run_benchmark.py`.
2. Add **experimental** `backend/src/aegis/engines/structural.py` for deterministic component-count, area, and centroid-displacement checks.
3. Add comprehensive tests in `backend/tests/test_phase5.py`.
4. Run `scripts/verify_all.ps1` and commit cleanly with complete interruption handover.
