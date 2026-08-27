# Deployment

The platform deploys as three managed pieces that mirror the local Docker
topology: **Neon** (Postgres warehouse), **Render** (the FastAPI service), and
**Vercel** (the React frontend).

```
  Vercel (static SPA)  ──/api──▶  Render (FastAPI)  ──▶  Neon (Postgres)
```

## 1. Database — Neon

1. Create a Neon project and a database named `ipl_insight`.
2. Copy the pooled connection string. Convert the scheme for psycopg 3:
   `postgresql://…`  →  `postgresql+psycopg://…` (the app also normalises this
   automatically, but setting it explicitly is clearer).
3. Load the schema and data from a machine with the repo checked out:

   ```bash
   export DATABASE_URL='postgresql+psycopg://…neon…/ipl_insight'
   make migrate    # alembic upgrade head
   make seed       # reference data
   make etl        # load deliveries (or your real Cricsheet import)
   make views      # refresh materialized views
   make train      # fit and persist the analytics models
   make advanced   # precompute player_advanced_metrics
   ```

Neon's storage autoscales, and its branching lets you fork the warehouse for a
staging environment without copying data.

## 2. API — Render

The `render.yaml` blueprint builds `backend/Dockerfile` and runs the API. In the
Render dashboard set the secrets the blueprint marks `sync: false`:

- `DATABASE_URL` — the Neon connection string from step 1.
- `FRONTEND_ORIGIN` — the Vercel URL (for CORS), e.g. `https://ipl-insight.vercel.app`.
- `GEMINI_API_KEY` — optional; enables Gemini-phrased narratives.

The service exposes `/health`, which Render polls for readiness. The model
artefacts are baked into the image at build time (`models/` is copied in), so the
container needs no training step at boot.

## 3. Frontend — Vercel

Import the repo, set the root directory to `frontend/`. `vercel.json` configures
the Vite build, the SPA rewrite, and — importantly — proxies `/api/*` to the
Render service so the browser talks to one origin and CORS is a non-issue in
normal use. Update the Render URL in `vercel.json` if your service name differs.

## Local full stack

`docker compose up --build` brings up Postgres, the API, and the nginx-served
frontend together (frontend on `:8080`, API on `:8000`). After the stack is up,
run the load chain against the compose database:

```bash
DATABASE_URL='postgresql+psycopg://ipl:ipl@localhost:5432/ipl_insight' \
  make migrate seed etl views train advanced
```

## CI

`.github/workflows/ci.yml` runs the test suite on every push: the pure-analytics
and provider tests always run; the integration tests run against a Postgres
service container seeded with the synthetic fixtures, so the full suite executes
in CI exactly as it does locally.
