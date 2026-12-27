# AEGIS — Cloud Deployment Report

**Date**: `2026-12-27`  
**GitHub Repository**: `https://github.com/rakshithhreddy-hue/AEGIS`  
**Code Checkpoint (before report)**: `f7564ab719f38bd6a1a1fc64feb334fd9c435993` (`origin/main` == `origin/master`)  
**Overall Status**: **`PARTIALLY_DEPLOYED`**

---

## 1. Deployed Components & Cost ($0 Mandatory Monthly Cost)

| Layer | Provider | Status | URL / Artifact | Cost |
|---|---|---|---|---|
| **Frontend** | **Vercel Hobby** (`rakshithhreddy-2565`) | **`DEPLOYED`** *(Vercel Auth protected)* | https://frontend-iota-five-80.vercel.app | **`$0 / mo`** |
| **Backend** | **Render Free Web Service** (`512 MB RAM`) | **`BLOCKED`** *(awaiting manual Render dashboard login)* | Blueprint ready: `render.yaml` + `backend/Dockerfile` | **`$0 / mo`** |
| **Database** | SQLite local / Neon Serverless PostgreSQL (recommended) | **`NOT_DEPLOYED`** *(ephemeral on Render Free until Neon linked)* | — | **`$0 / mo`** |
| **Storage** | Local / Cloudflare R2 (recommended) | **`NOT_DEPLOYED`** | — | **`$0 / mo`** |
| **Local Launcher** | Windows BAT | **`CREATED`** | `AEGIS_LAUNCH.bat` | `$0` |
| **EXE Wrapper** | `AEGIS_LAUNCH.exe` | **`NOT_CREATED`** (`csc` not on PATH; BAT launcher provided) | — | `$0` |

## 2. Actual Vercel Deployment Verification
- **Deployment ID**: `dpl_9AW31TMAM2tEhcpL8WyDTvzyoSEG`
- **Immutable URL**: `https://frontend-krx0nj81e-rakshithhreddy-2565.vercel.app`
- **Production Alias**: `https://frontend-iota-five-80.vercel.app`
- **Ready State**: `READY` (built in `20s`, `35` Vite modules)
- **Deployment Protection**: `vercel_authentication` enabled on the Hobby project.
- **Note**: Vercel recommended enabling 2FA at https://vercel.com/account/settings/authentication?setup=authenticator.

## 3. Actual Backend RAM Benchmark (Fits Render Free 512 MB with `multiscale_texture_v1`)
- Base Python 3.12: **`15.4 MB`** RSS
- Core deps (no PyTorch): **`96.9 MB`** RSS
- After `import aegis.main`: **`145.4 MB`** RSS
- After `multiscale_texture_v1` extract (`256×256` → `(16, 16, 20)`): **`154.8 MB`** RSS (~`357 MB` headroom under 512 MB)
- PyTorch `mobilenet_v3_small_v1` / `resnet18_v1`: exceeds 512 MB free-tier comfort margin.

## 4. Verification Summary
- **Ruff** (`backend/src backend/tests`): **`All checks passed!`**
- **Pytest**: **`103 passed, 1 warning in 112.03s`** (`0` failed, `0` skipped)
- **Frontend Build** (`tsc -b && vite build`): **`✓ 35 modules transformed. built in 1.16s`** (`index-DpFZ7h-8.js 285.47 kB`)

## 5. Exact Remaining Action to Finish Backend URL
1. Sign in to https://dashboard.render.com/ (free, no card required for Free Web Service).
2. Click **New + → Blueprint** and select `rakshithhreddy-hue/AEGIS`.
3. Render deploys `render.yaml` (`plan: free`, `rootDir: backend`, `healthCheckPath: /api/v1/health`) and provides `https://<service>.onrender.com`.
4. Set `VITE_API_BASE_URL=https://<service>.onrender.com/api/v1` in Vercel → **Settings → Environment Variables** and redeploy frontend.
5. Set `AEGIS_CORS_ORIGINS='["https://frontend-iota-five-80.vercel.app"]'` in Render → **Environment**.
