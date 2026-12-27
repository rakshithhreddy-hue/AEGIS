# AEGIS — Phase 81 Cloud Deployment Handover

- **Status**: `PARTIALLY_DEPLOYED` (`$0 / month`)
- **Frontend**: https://frontend-iota-five-80.vercel.app (Vercel Hobby, **public**, `ssoProtection: false`)
- **Backend**: https://aegis-spatial-api.onrender.com/api/v1/health (Render Free, 512 MB RAM, ephemeral `/tmp/aegis`)
- **Next Manual Steps**:
  1. Set `AEGIS_CORS_ORIGINS=["https://frontend-iota-five-80.vercel.app"]` in Render → Environment.
  2. Create free Neon PostgreSQL project & Cloudflare R2 private bucket when ready for durable cloud persistence.
  3. Keep PyTorch models (`mobilenet_v3_small_v1`, `resnet18_v1`) on local Windows until a >1 GB free host is available.
