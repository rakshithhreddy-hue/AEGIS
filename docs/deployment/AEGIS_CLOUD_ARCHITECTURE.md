# AEGIS — Cloud Architecture ($0 Free-Tier Topology)

```text
User Browser (HTTPS)
        │
        ▼
┌─────────────────────────────────────────┐
│  Vercel Hobby (Static React/Vite SPA)   │
│  frontend/dist + vercel.json rewrite    │
│  VITE_API_BASE_URL -> Render HTTPS URL  │
└───────────────────┬─────────────────────┘
                    │ HTTPS REST / CORS
                    ▼
┌─────────────────────────────────────────┐
│  Render Free Web Service (512 MB RAM)   │
│  FastAPI + Uvicorn (Python 3.12)        │
│  AEGIS_ROOT=/tmp/aegis                  │
│  Engine: multiscale_texture_v1 (~155MB) │
└───────────────┬─────────────────────────┘
                │ (Future durable migration)
                ▼
     Neon Serverless PostgreSQL ($0)
     + Cloud Object Storage (S3/R2)
```

## Key Design Notes
- Local Windows mode remains 100% unchanged: `VITE_API_BASE_URL` defaults to `/api/v1` (proxied by Vite to `http://127.0.0.1:8000`).
- Cloud backend runs strictly CPU-only with `AEGIS_MAX_CONCURRENCY=1` and `multiscale_texture_v1` to stay safely below 512 MB RAM.
- Public deployment without authentication/RBAC is **not** approved for sensitive or unattended production inspection data.
