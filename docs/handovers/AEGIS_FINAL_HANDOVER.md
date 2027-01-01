# AEGIS — Spatial Intelligence: Final Project Handover

**Date**: `2027-01-01`  
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`  
**GitHub Repository**: https://github.com/rakshithhreddy-hue/AEGIS  
**Branches**: `main` and `master` (cloud baseline `df8855b`; local V2 `6dbaa3b`; local V3 milestone commit follows)  
**Status**: Phase 80 Engineering Closeout + Phase 81 `$0/month` Cloud Deploy + **V3 Error Remediation Milestone Verified (`scripts/verify_all.ps1` EXIT 0)**

---

## 1. Live Public Deployment (`$0/month`)

| Component | URL | Host / Tier | Notes |
| --- | --- | --- | --- |
| **Public Frontend** | https://frontend-iota-five-80.vercel.app | Vercel Hobby (`$0/mo`) | SSO protection disabled (`ssoProtection: false`), public access enabled |
| **Backend API** | https://aegis-spatial-api.onrender.com | Render Free Web Service (`$0/mo`) | 512 MB RAM, CPU (`multiscale_texture_v1`), CORS configured for Vercel origin |
| **Health Endpoint** | https://aegis-spatial-api.onrender.com/api/v1/health | Render Free | Returns `200 OK` |

### Verified Online-vs-Local Parity
- **Online Reference Model**: `p55_pcb2_texture_ref_online` (`id: 323dd2264ffa434a935252800aab2d73`)
  - Trained on 5 normal `visa_pcb2` images (`0000.JPG`–`0004.JPG`)
  - `patchcore_lite` + `multiscale_texture_v1` (CPU, `256px`, `grid_size=16`, `1280` memory-bank patches, `threshold=1.8374`)
  - Active (`is_active: true`)
- **Test Image**: `data/datasets/demo_pcb2_pack/val/anomaly/000.JPG`
  - **Online**: `ANOMALOUS` · `score = 2.1274` · `threshold = 1.8374` · `3 regions`
  - **Local**: `ANOMALOUS` · `score = 2.1276` · `threshold = 1.8373` · `3 regions`

---

## 2. Local Environment Setup & Verification (Windows PowerShell)

```powershell
# 1. Configure project-local caches/temp under F:\ENGINEERING PROJECTS\AEGIS\.cache
. .\scripts\env.ps1

# 2. Run the full official verification gate (Ruff + Pytest + Frontend Build)
.\scripts\verify_all.ps1
```

## 3. Starting the Application Locally

You can use the Windows launcher scripts (`AEGIS_LAUNCH.bat`, `START_AEGIS.bat`, `STOP_AEGIS.bat`) or start manually:

```powershell
# Backend (FastAPI on port 8000)
. .\scripts\env.ps1
.\backend\.venv\Scripts\uvicorn.exe aegis.main:app --host 127.0.0.1 --port 8000

# Frontend (React 19 + Vite)
cd frontend
npm run dev
```

---

## 4. Recommended Category / Extractor Pairings (Phase 80 RGB Validation)

- **`visa_pcb1`**: `mobilenet_v3_small_v1` + `patchcore_lite` (`AUROC 0.9325`, `R 0.9000`, `FPR 0.1000`, `AU-PRO 0.8175`)
- **`visa_pcb2`**: `multiscale_texture_v1` + `patchcore_lite` (`AUROC 0.8800`, `R 0.8000`, `FPR 0.1500`, `AU-PRO 0.7925`)
- **`visa_candle`**: `mobilenet_v3_small_v1` + `patchcore_lite` (`AUROC 0.9500`, `R 0.9500`, `FPR 0.1500`, `AU-PRO 0.9695`)

---

## 5. Known Limitations & Operational Notes

- **Render Free Ephemeral Storage**: Models and inspection records stored under `/tmp/aegis` reset whenever the Render service restarts or redeploys. If reset, re-upload the 5 normal `visa_pcb2` images in the **Models** tab (or via `POST /api/v1/models/train` and `/activate`). Adding durable cloud storage/DB (e.g., Neon PostgreSQL + Cloudflare R2) is optional for permanent persistence.
- **Render Cold Starts**: The free instance sleeps after 15 minutes of inactivity; the first request takes ~50 seconds to wake up.
- **Local Hardware Scope**: Image-only static inspection; host RAM is 7.83 GB with 4 GB GTX 1650 Max-Q, so CPU fallback (`multiscale_texture_v1`) and bounded concurrency are preserved.
- **Preserved Working-Tree Items**: `frontend/tsconfig.tsbuildinfo`, `AEGIS/`, and `frontend/.gitignore` are left untracked/uncommitted intentionally.

---

## 6. Recent Git Commits & V3 Milestone Summary

### V5 Error Remediation, Sealed 20-Image External Challenge & Constrained RL (Local, Not Pushed)
- **Collage Gate Fixed**: `detect_composite_collage()` seam-correlation-drop rule catches **`CHAL-21`** (`1/1`) & **`SEAL-06`** (`1/1`) with **`0/32` CHAL** & **`0/19` SEAL** single-board FPs.
- **Preserved Checkpoints**: V2 (`dd68448b...`), V3 default (`50dc450f...`), V4 candidate (`9ebfc5af...`), **V5 candidate** (`7c8da190060ebda4cb24a5a9c041b54fdce47ee74c5809701a49c045b0bd1207`, `T_roi=0.90`, `val_macro_f1=0.8990`, `+31` new Wikimedia train photos, `CHAL-01..33` & `SEAL-01..20` 100% excluded).
- **Results**: `CHAL-01..33` exact defect match **`29.6% → 44.4%`** (`7/25` failures resolved); `SEAL-01..20` untouched **`28.6% → 42.9%`**; `solder_void=0.929`, `insufficient_solder=0.943`, `shifted_component=0.879`, `VisA` anomalies **`0.7625`**. Stage 1 FPN (frozen from V2) still drives white-bg FPR (`0.80–0.83`), so **V3 stays default**.
- **Constrained RL**: Lagrangian bandit (`1,975.3/1k`, `9` FN, `0%` rev) fixed collapse vs vanilla REINFORCE (`5,000.0/1k`); analytical Bayes cost-optimal remains best (`1,115.2/1k`, `1` FN, `12.8%` rev).
- **Dedicated V5 PDF Report**: [AEGIS_V5_COMPLETE_FALSE_POSITIVE_FALSE_NEGATIVE_REMEDIATION_REPORT.pdf](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/v5_remediation/AEGIS_V5_COMPLETE_FALSE_POSITIVE_FALSE_NEGATIVE_REMEDIATION_REPORT.pdf) (`26` pages, `17.65 MB`, all pages visually verified).
- **Verification**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `0`, Pytest **`113 passed, 1 warning`** (`130.37s`), Frontend `tsc -b && vite build` **`1.92s`**.

### External 33-Image Challenge, Active Learning, RL Triage & V4 Candidate (Local, Not Pushed)
- **Independent Real-World Challenge**: `47` Wikimedia Commons candidates audited (CC0/PD/CC BY/CC BY-SA); **`33` accepted** (`32` single-board optical PCBs + `1` 2×2 collage `CHAL-21`), **`14` rejected** honestly. Zero SHA-256 or dHash≤4 overlap with V2/V3/HIST-01..07.
- **Preserved Checkpoints**: V2 (`dd68448b...`), V3 default (`50dc450f...`), V4 candidate (`9ebfc5af99471e8f871543d2e1120858a698ac9f0c8846a7d2ec3f255889ade3`, Focal CE γ=1.5 + `400` VisA pixel-masked anomalies; **not promoted over V3** globally).
- **Results**: External single-board `n=32`: AUROC **`0.8667`**, AP **`0.9740`**, Recall **`1.000`** (`0` FN), V3 FPR `0.600` (`8/27` class match) vs V2/V4 FPR `0.800` (`7/27`). V4 recovered `solder_void` (`0.696→0.881`) and `VisA` anomalies (`0.050→0.738`), while V3 remained strongest on `v3_clean_test` (`0.890` vs `0.867`) & `PCBSPDefect` (`0.939` vs `0.928`).
- **Active Learning & RL**: `active_learning.py` (human-review-only, no auto-labeling, leakage blocker) + `rl_triage.py` (contextual-bandit REINFORCE; analytical Bayes cost-optimal `983.5/1k` beat linear REINFORCE `5,000.0/1k` — honest negative result).
- **Dedicated PDF Report**: [AEGIS_20_PLUS_INDEPENDENT_REAL_WORLD_PCB_CHALLENGE_AND_ACTIVE_LEARNING_REPORT.pdf](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/external_challenge_v4/AEGIS_20_PLUS_INDEPENDENT_REAL_WORLD_PCB_CHALLENGE_AND_ACTIVE_LEARNING_REPORT.pdf) (`21` pages, `9.64 MB`, visually verified).
- **Verification**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `0`, Pytest **`112 passed, 1 warning`** (`79.71s`), Frontend `tsc -b && vite build` **`1.14s`**.

### V3 Error Remediation Milestone (Local, Not Pushed)
- **Checkpoint**: `data/models/pcb_defect_detector_v3.pt` (`SHA-256: 50dc450f7d0d7593e3f8f50d372bd3c7a884be6bd423b3200d308a1f0fa83aa1`, `T_roi=0.85`, Stage 1 reused from `pcb_defect_detector_v2.pt`).
- **Locked Evaluation**:
  - `V3 Clean Test` (`n=1,215`): acc **`0.8897`** `[0.8709, 0.9061]` vs V2 `0.8840`, weighted F1 **`0.8876`** vs `0.8821`, macro F1 `0.8122` vs `0.8337`, binary AUROC **`0.9919`** / F1 **`0.9763`**, `solder_bridge → oxidation`: **`6 → 0`** (V2 original locked test `n=1,480` incl. cutouts was **`50`**).
  - `PCBSPDefect Locked Test` (`n=1,050`): acc **`0.9390`** `[0.9229, 0.9520]` vs V2 `0.2067`, weighted F1 **`0.9393`** vs `0.1839` (10-class macro F1 **`0.6575`** vs `0.1287`), `solder_bridge → oxidation`: **`4 → 1`**.
  - **Verification**: `scripts/verify_all.ps1` **EXIT 0** — Ruff `0`, Pytest **`110 passed, 1 warning`** (`93.40s`), Frontend `tsc -b && vite build` **`1.03s`**.
  - **Report**: `docs/validation/complete_history/AEGIS_V3_ERROR_REMEDIATION_AND_VALIDATION_REPORT.pdf` (9 pages, visually verified).

| Commit | Summary |
| --- | --- |
| `6dbaa3b` | `feat(aegis): Two-stage PCB defect detector v2, reliability gates, history register UI & validation report` |
| `b4e7619` | `feat(aegis): turnkey PCB1 setup, auto-selected backend, portable paths, and streamlined end-user UI` |
| `df8855b` | `fix(cors): allow live Vercel production origin in default cors_origins` |
| `58d3696` | `feat(deploy): Phase 81 public Vercel access, START/STOP_AEGIS launchers, and cloud acceptance docs` |
| `2aae6ad` | `docs(deploy): record live Vercel Hobby HTTPS URL and Render Free backend Blueprint handover` |

---

## 7. Key Reference Documents

- [AEGIS_FINAL_PROJECT_ACCEPTANCE_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/quality/AEGIS_FINAL_PROJECT_ACCEPTANCE_REPORT.md)
- [AEGIS_V3_ERROR_REMEDIATION_AND_VALIDATION_REPORT.pdf](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/complete_history/AEGIS_V3_ERROR_REMEDIATION_AND_VALIDATION_REPORT.pdf)
- [v2_vs_v3_locked_comparison.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/complete_history/v2_vs_v3_locked_comparison.json)
- [image_history_register_v3.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/complete_history/image_history_register_v3.json)
- [pcb_unified_manifest_v3.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/data/datasets/pcb_unified_manifest_v3.json)
- [AEGIS_COMPLETE_INDUSTRIAL_IMAGE_INSPECTION_AND_MODEL_VALIDATION_HISTORY.pdf](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/complete_history/AEGIS_COMPLETE_INDUSTRIAL_IMAGE_INSPECTION_AND_MODEL_VALIDATION_HISTORY.pdf)
- [image_history_register.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/complete_history/image_history_register.json)
- [v2_training_and_locked_eval.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/complete_history/v2_training_and_locked_eval.json)
- [pcb_unified_manifest_v2.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/data/datasets/pcb_unified_manifest_v2.json)
- [AEGIS_INDUSTRIAL_RELIABILITY_OVERHAUL_REPORT.pdf](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/industrial_overhaul/AEGIS_INDUSTRIAL_RELIABILITY_OVERHAUL_REPORT.pdf)
- [overhaul_evaluation_summary.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/industrial_overhaul/overhaul_evaluation_summary.json)
- [dataset_manifest.json](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/validation/industrial_overhaul/dataset_manifest.json)
- [PHASE81_PUBLIC_CLOUD_DEPLOYMENT_ACCEPTANCE_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/quality/PHASE81_PUBLIC_CLOUD_DEPLOYMENT_ACCEPTANCE_REPORT.md)
- [PHASE81_CLOUD_DEPLOYMENT_HANDOVER.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/handovers/PHASE81_CLOUD_DEPLOYMENT_HANDOVER.md)
- [PHASE81_CLOUD_OPERATOR_GUIDE.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/handovers/PHASE81_CLOUD_OPERATOR_GUIDE.md)
- [AEGIS_CLOUD_DEPLOYMENT_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/deployment/AEGIS_CLOUD_DEPLOYMENT_REPORT.md)
- [PHASE80_RGB_CROSS_CATEGORY_REQUALIFICATION_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/research/PHASE80_RGB_CROSS_CATEGORY_REQUALIFICATION_REPORT.md)
- [PHASE79_RGB_PIPELINE_UNIFICATION_AND_CROSS_CATEGORY_QUALIFICATION_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/research/PHASE79_RGB_PIPELINE_UNIFICATION_AND_CROSS_CATEGORY_QUALIFICATION_REPORT.md)
- [PHASE78_CROSS_CATEGORY_OOF_QUALIFICATION_AND_POLICY_INTEGRITY_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/research/PHASE78_CROSS_CATEGORY_OOF_QUALIFICATION_AND_POLICY_INTEGRITY_REPORT.md)
- [PHASE75_AUDIT_COVERAGE_AND_CONSOLE_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/quality/PHASE75_AUDIT_COVERAGE_AND_CONSOLE_REPORT.md)
