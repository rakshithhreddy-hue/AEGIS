# AEGIS — Phase 81 Cloud Operator Guide

- **Public Frontend URL** (no Vercel login required): https://frontend-iota-five-80.vercel.app
- **Backend Health URL**: https://aegis-spatial-api.onrender.com/api/v1/health
- **Local Windows Start**: double-click `START_AEGIS.bat` (or `AEGIS_LAUNCH.bat`).
- **Local Windows Stop**: double-click `STOP_AEGIS.bat`.

## Required Render Environment Variable (One-Time Dashboard Step)
In Render → `aegis-spatial-api` → **Environment**, add:
- `AEGIS_CORS_ORIGINS` = `["https://frontend-iota-five-80.vercel.app"]`
Then click **Save Changes**.

## Free-Tier Limitations
- Monthly cost is **$0/mo**.
- Render Free sleeps after 15 minutes of inactivity (~50s wake-up on the next request).
- `/tmp/aegis` on Render Free is ephemeral until **Neon PostgreSQL** and **Cloudflare R2** are linked.
