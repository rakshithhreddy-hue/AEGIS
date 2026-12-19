# Section 07 — Research & Competitive Intelligence

- **Verification Date**: `2026-12-19`
- **Status**: Web-researched (see sources below). Benchmark figures are literature ranges from cited summaries — **not** AEGIS-measured results.

## 1. Anomaly Detection Approaches Evaluated

| Approach | Core Mechanism | Training Data | Localisation | Compute / Memory | Practical Suitability for AEGIS (7.8 GB RAM / 4 GB VRAM) |
|---|---|---|---|---|---|
| **PaDiM** | Pretrained CNN/multi-scale patch embeddings modeled with multivariate Gaussian distributions + Mahalanobis distance | Small–moderate normal-only | Strong pixel-level | Moderate (covariance matrices scale with patch dim) | **Selected (Baseline)** — Fast fitting, deterministic, low inference cost with ridge/diagonal shrinkage |
| **PatchCore** | Neighborhood-aware patch feature memory bank with greedy coreset subsampling + k-NN distance | Small normal-only (10–100) | State-of-the-art pixel-level | High if full bank kept; **viable with coreset cap** | **Selected (Secondary)** — High accuracy with configurable coreset budget |
| **EfficientAD** | Student-teacher distillation + patch description network | Moderate–large normal-only | Strong local & logical | Low inference footprint | High-value future extension (requires GPU training budget) |
| **WinCLIP / AnomalyCLIP** | Zero-shot Vision-Language (CLIP) with prompt ensembling & sliding windows | Zero-shot | Moderate | High VRAM for CLIP backbone | Deferred / optional (heavy for 1.1 GB free RAM / 4 GB VRAM) |
| **Anomalib** | Open-source Intel framework unifying PaDiM, PatchCore, EfficientAD, WinCLIP | Varies | Varies | Heavy dependency tree | Evaluated; modular AEGIS engine keeps adapter boundary so Anomalib/ONNX can be plugged in without tight coupling |

## 2. Competitive Landscape

| Platform | Philosophy | Key Strengths | Documented Limitations | AEGIS Opportunity |
|---|---|---|---|---|
| **LandingAI (LandingLens)** | Data-centric, cloud-first low-code AI | Small-dataset efficiency, accessible UI | Cloud-first, MLOps/API overhead, usage-based cost forecasting | Local-first, zero recurring cloud cost, transparent evidence |
| **Instrumental** | Assembly/electronics root-cause analytics | Serial-number traceability, NPI yield insights | Focused on electronics/discrete assembly | General-purpose static image inspection with explicit abstention |
| **Cognex (VisionPro / In-Sight)** | Ruggedized hardware + software ecosystem | Decades of industrial data, high-speed edge cameras | Proprietary hardware lock-in, high cost | Hardware-agnostic, open modular architecture |
| **Siemens Industrial Edge / VIC** | OT-centric automation integration | Closed-loop PLC control, line ejection | Tied to Siemens stack, rigid prototyping | Software-only research & inspection platform |

## 3. Dataset Licenses & Restrictions

| Dataset | License | Commercial Use | Research Use | Source |
|---|---|---|---|---|
| **MVTec AD** | CC BY-NC-SA 4.0 | **Not permitted** | Permitted (with attribution & share-alike) | https://www.mvtec.com |
| **MVTec LOCO AD** | CC BY-NC-SA 4.0 | **Not permitted** | Permitted (with attribution & share-alike) | https://www.mvtec.com |
| **VisA** (Amazon) | CC BY 4.0 | **Permitted** (with attribution) | Permitted | https://opendata.aws |

> **Policy**: AEGIS will never bundle or redistribute restricted datasets (MVTec AD / LOCO AD). Synthetic reference fixtures are generated locally inside tests for automated QA.

## 4. Architecture Selection & Self-Review

**Decision**: Implement a modular **Anomaly Detection Engine** (`BaseAnomalyDetector`) with:
1. **`padim_lite` (Default Baseline)**: Multi-scale patch feature extraction (pluggable `FeatureExtractor`: lightweight OpenCV/NumPy multi-scale texture-gradient-color patch descriptor by default for zero-download reliability, with optional PyTorch `torchvision` ResNet18/MobileNetV3 extractor when weights/RAM allow) + regularized per-patch Mahalanobis distance modeling.
2. **`patchcore_lite` (Secondary)**: L2-normalized patch memory bank with configurable coreset subsampling cap + exact k-NN scoring.

**Key Risks Noted (Self-Review — not independent verification)**:
- Classical descriptors underperform deep ImageNet features on subtle semantic/missing-component anomalies; UI and model metadata must explicitly report which feature extractor produced each result.
- Anomaly scores are **uncalibrated distance scores**, not calibrated probabilities, unless explicitly calibrated on a labeled validation set.
