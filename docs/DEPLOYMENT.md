# Deployment Guide

LEADFORGE AI uses four services:

| Layer | Service | What it hosts |
|---|---|---|
| Source code | GitHub | `rithvik-code/LEADFORGE-AI` on branch `main` |
| Database | Supabase | Managed PostgreSQL |
| Backend API | Render | FastAPI web service (`render.yaml`) |
| Frontend | Vercel | Vite React SPA (`frontend/vercel.json`) |

```mermaid
flowchart LR
    U["Browser"] --> V["Vercel: React SPA"]
    V -->|"HTTPS + X-Admin-Key"| R["Render: FastAPI /api/v1"]
    R -->|"psycopg, TLS"| S[("Supabase PostgreSQL")]
    G["GitHub main branch"] -->|"auto deploy"| R
    G -->|"auto deploy"| V
```

## 1. Supabase (PostgreSQL)

1. Create a project at <https://supabase.com/dashboard>.
2. Open **Project Settings → Database → Connection string** and copy the **Session pooler** URI (port `5432`). It uses IPv4, so Render can reach it.
   - Format: `postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require`
   - Do not use the direct `db.<project-ref>.supabase.co` host on Render. It is IPv6-only unless the paid IPv4 add-on is enabled.
   - Do not use the transaction pooler (port `6543`) for migrations.
3. Keep the password URL-safe or URL-encode special characters.
4. The backend accepts `postgresql://` and upgrades it to `postgresql+psycopg://` automatically.

The Render start command runs `alembic upgrade head` before Uvicorn starts. This creates all tables, including the four advanced-intelligence tables (`lead_intelligence_events`, `lead_experiments`, `identity_matches`, `action_policy_audits`).

To migrate manually from your machine:

```bash
DATABASE_URL="postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require" alembic upgrade head
```

## 2. Render (FastAPI backend)

1. Push this repository to GitHub (`main` branch).
2. In Render, choose **New → Blueprint** and select the repository. Render reads `render.yaml` from the repo root.
3. Fill the secret values that Render prompts for:
   - `DATABASE_URL`: the Supabase **Session pooler** URI from step 1.
   - `LLM_API_KEY`: optional. Leave empty to use the clearly labelled deterministic fallback engine.
   - `ADMIN_API_KEY`: optional but recommended for a public deployment. The frontend sends it as `X-Admin-Key` from the Settings page.
   - `CORS_ORIGINS`: the Vercel production URL, for example `https://leadforge-ai.vercel.app`. Add multiple origins separated by commas. You can also add a preview URL or a custom domain.
4. Deploy. The service name is `leadforge-api`, so the expected URL is `https://leadforge-api.onrender.com`.
   - If Render assigns a different URL, update `VITE_API_BASE_URL` in Vercel (step 3).
   - `render.yaml` already sets `CORS_ORIGINS` to the current Vercel production URL `https://leadforge-ai-eight-delta.vercel.app`. Add any preview or custom-domain origins in the Render dashboard.
5. Check health:
   - `https://leadforge-api.onrender.com/health`
   - `https://leadforge-api.onrender.com/api/v1/system/health`
   - `https://leadforge-api.onrender.com/docs`

Notes:

- The free plan spins down after 15 idle minutes and wakes in about a minute. The first request after idle can be slow.
- `AUTO_SEND_FOLLOWUPS=true` keeps delivery simulated. No real email, Instagram, WhatsApp or SMS message is sent.
- `render.yaml` pins Python `3.14.10` with `PYTHON_VERSION`.

## 3. Vercel (React frontend)

A Vercel project named `leadforge-ai` is already created with Root Directory `frontend`, Framework Preset `Vite`, and the production environment variable `VITE_API_BASE_URL=https://leadforge-api.onrender.com/api/v1`. The current production URL is <https://leadforge-ai-eight-delta.vercel.app>.

1. In Vercel, open the `leadforge-ai` project → **Settings → Git** and connect `rithvik-code/LEADFORGE-AI` if it is not connected yet. The CLI connection failed because the Vercel account needs GitHub access to the repository. After connecting, pushes to `main` auto-deploy.
2. Confirm **Root Directory** is `frontend` and **Framework Preset** is `Vite`.
3. Confirm the Production environment variable:
   - `VITE_API_BASE_URL=https://leadforge-api.onrender.com/api/v1`
4. `frontend/vercel.json` rewrites client-side routes to `/index.html`, so deep links such as `/leads/<id>` work on refresh.
5. After Render is live, open the Vercel URL. In **Settings**, enter the same `ADMIN_API_KEY` value if you configured one on Render.
6. If Render assigns a different URL, update `VITE_API_BASE_URL` in Vercel and redeploy.

The browser calls the Render API directly. Vercel does not proxy API traffic, so Render cold starts do not hit a Vercel function timeout.

## 4. GitHub

- Branch: `main`.
- Pushing to `main` triggers Render and Vercel auto-deploy.
- `.github/workflows/ci.yml` runs backend pytest, frontend typecheck, frontend tests and the production build on pushes and pull requests.
- Never commit `.env`, `frontend/.env.local`, `.vercel`, or real keys. Use the Render and Vercel dashboards for secrets.

## Environment variable summary

| Variable | Where | Required | Notes |
|---|---|---|---|
| `DATABASE_URL` | Render | Yes | Supabase session pooler URI |
| `CORS_ORIGINS` | Render | Yes for browser access | Comma-separated Vercel origins |
| `ADMIN_API_KEY` | Render | Recommended | Protects private API routes; webhooks stay public |
| `LLM_API_KEY` | Render | No | Empty means deterministic fallback mode |
| `LLM_PROVIDER` | Render | No | `auto` uses the live LLM only when a key exists |
| `LLM_MODEL`, `LLM_BASE_URL` | Render | No | OpenAI-compatible provider settings |
| `AUTO_SEND_FOLLOWUPS` | Render | No | `true` keeps simulated delivery |
| `VITE_API_BASE_URL` | Vercel | Yes | `https://<render-service>.onrender.com/api/v1` |

## Local verification before deploying

```bash
# Backend tests
python -m pytest backend/tests -q --disable-warnings

# Frontend checks
cd frontend
npm run typecheck
npm test
npm run build
```

## Limitations

- Supabase, Render and Vercel were configured from this repository, but the live cloud deployment must be completed in each provider dashboard with your account credentials.
- PostgreSQL/Supabase was not exercised against a live Supabase project in this workspace. The Alembic migration and SQLAlchemy models are written for PostgreSQL, but verify the first Render deploy logs.
- Free Render services sleep after idle time. Use a paid instance for always-on production traffic.
