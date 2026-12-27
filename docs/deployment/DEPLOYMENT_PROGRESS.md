# AEGIS — Cloud Deployment Progress Log

**Date**: `2026-12-27`

- [x] **Task 1**: GitHub state verified (`origin/main` == `origin/master` == `481d38e59afe2db3a6565af8ceb307e47222dac0`, `gh` logged in as `rakshithhreddy-hue`).
- [x] **Architecture & RAM Audit**: Measured actual backend RSS (`145.4 MB` import, `154.8 MB` after `multiscale_texture_v1` extraction); caught Windows default `DEFAULT_AEGIS_ROOT` and hardcoded `/api/v1` frontend paths.
- [x] **Cloud Configs**: Added `frontend/vercel.json`, `VITE_API_BASE_URL` support in `frontend/src/api.ts`/`App.tsx`/`AuditTab.tsx`, `render.yaml`, and `backend/Dockerfile`.
- [x] **Windows Launcher**: Created `AEGIS_LAUNCH.bat` with duplicate-instance detection and isolated demo DB support.
- [ ] **Verification**: Running `.\scripts\verify_all.ps1`.
- [ ] **Vercel Frontend Deploy**: Ready to run via authenticated Vercel CLI (`rakshithhreddy-2565`, Hobby `$0/mo`).
- [ ] **Render Backend Deploy**: Ready via `render.yaml`; requires manual user login in Render dashboard (no Render CLI installed).
