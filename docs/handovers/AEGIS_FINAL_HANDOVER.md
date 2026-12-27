# AEGIS — Final Operator & Developer Handover

**Date**: `2026-12-27`  
**Project Root**: `F:\ENGINEERING PROJECTS\AEGIS`  
**GitHub**: `https://github.com/rakshithhreddy-hue/AEGIS`  
**Branches**: `main` and `master` (synchronized at Phase 80 closeout)

---

## 1. Environment Setup & Verification (Windows PowerShell)

```powershell
# 1. Configure project-local caches/temp under F:\ENGINEERING PROJECTS\AEGIS\.cache
. .\scripts\env.ps1

# 2. Run the full official verification gate (Ruff + Pytest + Frontend Build)
.\scripts\verify_all.ps1
```

## 2. Starting the Application Locally

```powershell
# Backend (FastAPI on port 8000)
. .\scripts\env.ps1
.\backend\.venv\Scripts\uvicorn.exe aegis.main:app --host 127.0.0.1 --port 8000

# Frontend (React 19 + Vite)
cd frontend
npm run dev
```

## 3. Recommended Category/Extractor Pairings (Phase 80 RGB Validation)

- **`visa_pcb1`**: `mobilenet_v3_small_v1` + `patchcore_lite` (`AUROC 0.9325`, `R 0.9000`, `FPR 0.1000`, `AU-PRO 0.8175`)
- **`visa_pcb2`**: `multiscale_texture_v1` + `patchcore_lite` (`AUROC 0.8800`, `R 0.8000`, `FPR 0.1500`, `AU-PRO 0.7925`)
- **`visa_candle`**: `mobilenet_v3_small_v1` + `patchcore_lite` (`AUROC 0.9500`, `R 0.9500`, `FPR 0.1500`, `AU-PRO 0.9695`)

## 4. Key Reference Documents

- [AEGIS_FINAL_PROJECT_ACCEPTANCE_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/quality/AEGIS_FINAL_PROJECT_ACCEPTANCE_REPORT.md)
- [PHASE80_RGB_CROSS_CATEGORY_REQUALIFICATION_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/research/PHASE80_RGB_CROSS_CATEGORY_REQUALIFICATION_REPORT.md)
- [PHASE79_RGB_PIPELINE_UNIFICATION_AND_CROSS_CATEGORY_QUALIFICATION_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/research/PHASE79_RGB_PIPELINE_UNIFICATION_AND_CROSS_CATEGORY_QUALIFICATION_REPORT.md)
- [PHASE78_CROSS_CATEGORY_OOF_QUALIFICATION_AND_POLICY_INTEGRITY_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/research/PHASE78_CROSS_CATEGORY_OOF_QUALIFICATION_AND_POLICY_INTEGRITY_REPORT.md)
- [PHASE75_AUDIT_COVERAGE_AND_CONSOLE_REPORT.md](file:///F:/ENGINEERING%20PROJECTS/AEGIS/docs/quality/PHASE75_AUDIT_COVERAGE_AND_CONSOLE_REPORT.md)

**Phase 80 is the final planned development and qualification phase.**
