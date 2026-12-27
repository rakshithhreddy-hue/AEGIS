# AEGIS — Cloud & Local Operator Guide

## 1. Local Windows Launch (One-Click)
Double-click `AEGIS_LAUNCH.bat` in `F:\ENGINEERING PROJECTS\AEGIS\` (or run it from PowerShell):
```powershell
.\AEGIS_LAUNCH.bat
```
- Uses `. .\scripts\env.ps1` so caches/temp stay inside `.cache\`.
- Checks ports `8000` and `5173` to prevent duplicate instances.
- Uses `.cache\demo_live` automatically if present so your original `data\db\aegis.db` stays untouched.
- Opens `http://127.0.0.1:5173/` automatically.
- To stop cleanly: close the two launcher windows or press `Ctrl+C` in each.

## 2. Cloud Frontend (Vercel Hobby — $0/mo)
- Build command: `npm run build` (inside `frontend/`)
- Output directory: `dist`
- Environment variable (once backend is live): `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`
- SPA routing handled by `frontend/vercel.json`.

## 3. Cloud Backend (Render Free Web Service — $0/mo)
1. Sign in at https://dashboard.render.com/ (no credit card required for Free Web Service).
2. Click **New + → Blueprint** and connect `https://github.com/rakshithhreddy-hue/AEGIS`.
3. Render reads `render.yaml` automatically (`plan: free`, `rootDir: backend`, `healthCheckPath: /api/v1/health`).
4. Note the deployed HTTPS URL `https://<service>.onrender.com`.
5. Set `VITE_API_BASE_URL=https://<service>.onrender.com/api/v1` in Vercel project settings and redeploy frontend.
6. Set `AEGIS_CORS_ORIGINS='["https://<your-vercel-domain>"]'` in Render environment variables.

## 4. Known Free-Tier Operational Notes
- **Cold Start**: Render Free spins down after 15 minutes of inactivity (~50s wake-up).
- **Ephemeral Disk**: Files written to `/tmp/aegis` on Render Free are lost on redeploy/restart until migrated to Neon PostgreSQL + object storage.
- **No Auth/RBAC**: Do not upload confidential industrial images to an unauthenticated public URL.
