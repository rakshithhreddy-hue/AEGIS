# AEGIS — Cloud Deployment Assessment ($0 Free-Tier Evaluation)

**Date**: `2026-12-27`  
**Base Commit**: `481d38e59afe2db3a6565af8ceb307e47222dac0` (`origin/main` == `origin/master`)

---

## 1. Local Architecture & Cloud-Readiness Dependencies

| Component | Current Local Form | Cloud Requirement / Adaptation |
|---|---|---|
| **Frontend** | React 19 + TypeScript + Vite SPA (`frontend/src/`) | Static build (`dist/`), SPA rewrite (`frontend/vercel.json`), configurable `VITE_API_BASE_URL` (default `/api/v1`). |
| **Backend** | FastAPI + Uvicorn + SQLAlchemy (`backend/src/aegis/`) | Linux container / Python 3.12 runtime; **must set `AEGIS_ROOT`** (defaults to `F:\ENGINEERING PROJECTS\AEGIS` on Windows). |
| **Inference Engine** | `multiscale_texture_v1` (OpenCV/NumPy/SciPy) & `mobilenet_v3_small_v1` (PyTorch CPU) | `multiscale_texture_v1` fits in free-tier RAM; **PyTorch + `resnet18_v1` exceeds 512 MB free-tier RAM**. |
| **Database** | SQLite (`data/db/aegis.db`, WAL mode) | Ephemeral filesystem on free PaaS; **Neon Serverless PostgreSQL ($0/mo)** recommended for durable persistence. |
| **File Storage** | Local uploads, models, derived PNGs, JSON reports | Ephemeral on free PaaS; requires cloud object storage (e.g., Cloudflare R2) before multi-user production use. |
| **Auth / RBAC** | None (`LOCAL_UNAUTHENTICATED_OPERATOR`) | **Unattended public deployment remains `NO-GO`** until backend auth/RBAC is added. |

---

## 2. Measured Backend Memory Footprint (Actual Host Measurements, 2026-12-27)

| Stage | Process RSS | Fits 512 MB Free Tier? |
|---|---:|---|
| Base Python 3.12 | `15.4 MB` | Yes |
| Core deps (`fastapi`, `uvicorn`, `sqlalchemy`, `cv2`, `sklearn`, `scipy`, `PIL`, `numpy`, no PyTorch) | `96.9 MB` | Yes |
| After `import aegis.main` | `145.4 MB` | Yes *(cold import ~49s on constrained laptop)* |
| After `multiscale_texture_v1` extract (`256×256` → `(16, 16, 20)`) | `154.8 MB` | **Yes** (~`357 MB` headroom) |
| `mobilenet_v3_small_v1` / `resnet18_v1` (PyTorch CPU) | High (>512 MB peak with model + image) | **No on 512 MB** (requires >= 1–2 GB RAM) |

---

## 3. Free-Tier Hosting Provider Matrix ($0 Mandatory Monthly Cost)

| Layer | Provider | Free Limits | Card Required? | Overages / Sleep | Verdict |
|---|---|---|---|---|---|
| **Frontend** | **Vercel Hobby** | 100 GB bandwidth/mo, 1M CDN req/mo, HTTPS, non-commercial | No | Pauses at cap (no surprise charges) | **Selected (CLI authenticated)** |
| **Backend** | **Render Free Web Service** | 512 MB RAM, 0.1 CPU, 750 hrs/mo, HTTPS | No | Spins down after 15 min idle (~50s cold start); **ephemeral disk** | **Selected (`render.yaml` ready; requires manual dashboard login)** |
| **Backend (Alt)** | Koyeb Free | 512 MB RAM, 0.1 vCPU, 2–2.5 GB disk | **Yes** (card pre-auth hold) | Scales to zero | Rejected (card hold) |
| **Backend (Alt)** | Hugging Face Spaces (CPU Basic) | 2 vCPU, 16 GB RAM, 50 GB ephemeral disk | No for Static; **PRO ($9/mo)** often required for new compute Spaces | Sleeps after 48h idle | Alternative if user has compute-enabled Space |
| **Database** | **Neon Free PostgreSQL** | 1 GB/project, 100 CU-hrs/mo, 5 GB egress, no expiry | No | Scales to zero after 5 min | **Recommended durable DB** |
