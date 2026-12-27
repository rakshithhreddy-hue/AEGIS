# AEGIS — Phase 81 Public Cloud Deployment Acceptance Report

**Date**: `2026-12-27`  
**GitHub Repository**: `https://github.com/rakshithhreddy-hue/AEGIS`  
**Base Checkpoint**: `2aae6ad85dfb548b3cd31ede6e7ed64ff18174cd` (`origin/main` == `origin/master`)  
**Monthly Cost**: **`$0 / month`** (zero paid plans, zero payment cards entered)  
**Final Status**: **`PARTIALLY_DEPLOYED`**

---

## 1. Completed in Phase 81

| Item | Status | Evidence |
|---|---|---|
| Public Vercel Frontend (no login required) | **`VERIFIED`** | `ssoProtection: false` disabled via Vercel CLI on `prj_nEQazCZPOa7XEXOiIZJlEuJ7Im0E`; https://frontend-iota-five-80.vercel.app |
| Production `VITE_API_BASE_URL` | **`CONFIGURED`** | `https://aegis-spatial-api.onrender.com/api/v1` |
| Render Free Backend | **`DEPLOYED`** | https://aegis-spatial-api.onrender.com/api/v1/health (`multiscale_texture_v1` available; sleeps after 15 min idle with ~50s cold start) |
| Local Windows Launchers | **`CREATED`** | `START_AEGIS.bat`, `STOP_AEGIS.bat`, `AEGIS_LAUNCH.bat` |

## 2. Exact Remaining Blockers (Require External Dashboard Setup)

1. **Render CORS (`AEGIS_CORS_ORIGINS`)**: Not yet set in Render → Environment (`["https://frontend-iota-five-80.vercel.app"]`).
2. **Durable Database (Neon Serverless PostgreSQL, `$0/mo`)**: Not yet created/linked; Render Free `/tmp/aegis` SQLite is ephemeral.
3. **Private Object Storage (Cloudflare R2, `$0/mo` allowance)**: Not yet created/linked; uploaded images are not durable across Render restarts.
4. **Cloud Trained Model & Auth/RBAC**: No `.pkl` model artifact uploaded on Render (`models_count: 0`). Auth/RBAC deferred per owner decision; public write endpoints carry unauthenticated-access risk.
5. **Render Free Timeout**: Cold starts after 15 min idle take ~50s on 0.1 CPU; previous `POST /api/v1/inspections` timed out with `HTTP_STATUS: 000`.
