# AEGIS — Spatial Intelligence: Final Project Handover

**Date**: `2026-12-28`  
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`  
**GitHub Repository**: https://github.com/rakshithhreddy-hue/AEGIS  
**Branches**: `main` and `master` (synchronized at `df8855b62d93cdc12c7fad73fd2d112d40fb94dd`)  
**Status**: Phase 80 Engineering Closeout Complete + Phase 81 `$0/month` Public Cloud Deployment Live & Verified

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

## 6. Recent Git Commits

| Commit | Summary |
| --- | --- |
| `df8855b` | `fix(cors): allow live Vercel production origin in default cors_origins` |
| `58d3696` | `feat(deploy): Phase 81 public Vercel access, START/STOP_AEGIS launchers, and cloud acceptance docs` |
| `2aae6ad` | `docs(deploy): record live Vercel Hobby HTTPS URL and Render Free backend Blueprint handover` |
| `f7564ab` | `feat(deploy): add Vercel/Render zero-cost cloud configs, VITE_API_BASE_URL support, AEGIS_LAUNCH.bat, and deployment docs` |
| `481d38e` | `docs(aegis): Phase 80 final project acceptance report and operator handover (project closeout)` |

---

## 7. Key Reference Documents

- [AEGIS_FINAL_PROJECT_ACCEPTANCE_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/quality/AEGIS_FINAL_PROJECT_ACCEPTANCE_REPORT.md)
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
