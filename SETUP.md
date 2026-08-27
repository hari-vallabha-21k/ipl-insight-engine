# Setup Guide — IPL Insight Engine

Running the full platform locally **without Docker**.

## Setup guide (no Docker)

This runs the whole platform on your own machine with **no Docker** — you install
PostgreSQL, Python, and Node natively, then run a handful of commands. Total time
is about 15–20 minutes, most of it downloads.

The stack has three parts that run as three processes:

```
  React frontend (port 5173)  ──/api──▶  FastAPI backend (port 8000)  ──▶  PostgreSQL (port 5432)
```

You'll open **two terminals** at the end: one for the backend, one for the
frontend. PostgreSQL runs in the background as a service.

---

### 1. Install the prerequisites

You need three things. Check whether you already have them:

```bash
python --version    # need 3.11 or newer (3.12 recommended)
node --version      # need 18 or newer (22 recommended)
psql --version      # need PostgreSQL 14 or newer (16 recommended)
```

Install whatever is missing:

**Python** — https://www.python.org/downloads/
On Windows, tick **"Add Python to PATH"** in the installer.

**Node.js** — https://nodejs.org/ (the LTS build). This includes `npm`.

**PostgreSQL** — this is the only OS-specific one:

- **Windows:** Download the installer from
  https://www.postgresql.org/download/windows/ (the EDB installer). During setup
  it asks for a password for the built-in `postgres` superuser — **remember it**.
  Accept the default port `5432`. The installer includes `psql` and the pgAdmin
  GUI. After installing, you may need to add PostgreSQL's `bin` folder (e.g.
  `C:\Program Files\PostgreSQL\16\bin`) to your PATH so `psql` works in a terminal.
- **macOS:** Easiest is **Postgres.app** from https://postgresapp.com/ — download,
  drag to Applications, open it, click "Initialize". Then add its bin to PATH as
  the app instructs. (Or, with Homebrew: `brew install postgresql@16 && brew
  services start postgresql@16`.)
- **Linux (Ubuntu/Debian):**
  ```bash
  sudo apt update && sudo apt install -y postgresql postgresql-contrib
  sudo systemctl enable --now postgresql
  ```

---

### 2. Create the database and user

The app expects a database called `ipl_insight` owned by a user `ipl` with
password `ipl` (all configurable — see step 4). Create them.

Open a terminal and connect to PostgreSQL **as the superuser**:

- **Windows:** open "SQL Shell (psql)" from the Start menu, or run
  `psql -U postgres` and enter the password you set during install.
- **macOS (Postgres.app):** run `psql` (it connects as your user, who is a
  superuser).
- **macOS (Homebrew):** run `psql postgres`.
- **Linux:** run `sudo -u postgres psql`.

At the `postgres=#` prompt, paste these three lines:

```sql
CREATE ROLE ipl WITH LOGIN PASSWORD 'ipl';
CREATE DATABASE ipl_insight OWNER ipl;
GRANT ALL PRIVILEGES ON DATABASE ipl_insight TO ipl;
```

Making `ipl` the **owner** matters: it lets that role create the `pg_trgm` and
`unaccent` extensions the search feature needs (both are "trusted" extensions in
modern PostgreSQL, so no superuser step is required later). Type `\q` to exit.

> **Sanity check:** `psql -U ipl -d ipl_insight -h localhost` should connect and
> show `ipl_insight=>`. If it does, the database half is done.

---

### 3. Set up and load the backend

From the project root:

```bash
cd backend

# Create an isolated Python environment so nothing touches your system Python.
python -m venv .venv

# Activate it:
#   Windows (PowerShell):   .venv\Scripts\Activate.ps1
#   Windows (cmd):          .venv\Scripts\activate.bat
#   macOS / Linux:          source .venv/bin/activate

# Install all backend dependencies (app + dev/test tools).
pip install -r requirements-dev.txt
```

---

### 4. Point the app at your database

The backend reads configuration from a `.env` file. Create one from the template:

```bash
# still in backend/
cp .env.example .env          # Windows: copy .env.example .env
```

Open `backend/.env` and make sure this line matches the user/password/database
from step 2 (the default already does, if you used `ipl`/`ipl`/`ipl_insight`):

```
DATABASE_URL=postgresql+psycopg://ipl:ipl@localhost:5432/ipl_insight
MODELS_DIR=../models
ENVIRONMENT=local
```

Leave `GEMINI_API_KEY` unset — the AI insight feature works without it using a
built-in generator. (If you later want Google Gemini to phrase the narratives,
put a key here; everything else is identical.)

---

### 5. Build the warehouse and models

This is the data pipeline: create the tables, generate the dataset, load it,
build the analytics views, train the models, and precompute advanced metrics. Run
these **from the project root** with the virtualenv still active.

> **Note on the dataset:** the project ships with a *cricket-aware synthetic data
> generator* (step 5b), because real ball-by-ball IPL data isn't redistributed
> with the code. The generated data is statistically realistic (calibrated to
> real IPL scoring rates) so every feature works and every number is internally
> consistent — but the player names are placeholders like `CSKplayer05`. The
> schema matches the real Cricsheet format, so swapping in real data later is
> straightforward.

Set `PYTHONPATH` so the modules resolve (the Makefile does this automatically,
but if you're running commands by hand):

```bash
#   Windows (PowerShell):   $env:PYTHONPATH = "backend;."
#   Windows (cmd):          set PYTHONPATH=backend;.
#   macOS / Linux:          export PYTHONPATH=backend:.
```

**If you have `make`** (macOS/Linux usually do; on Windows you'd install it
separately), the whole chain is one command:

```bash
make migrate seed etl views train advanced
```

**If you don't have `make`** (most Windows setups), run the equivalent commands
one by one from the project root:

```bash
# a. Create all tables + extensions (pg_trgm, unaccent) via migrations
cd backend && alembic upgrade head && cd ..

# b. Generate the synthetic dataset into data/raw/
python tests/fixtures/generate_sample_data.py --out data/raw

# c. Load it into PostgreSQL (extract → transform → validate → load)
python -m etl.pipeline --raw-dir data/raw

# d. Create/refresh the analytics materialized views
#    (uses the plain postgresql:// URL, not the +psycopg one)
psql "postgresql://ipl:ipl@localhost:5432/ipl_insight" -f sql/03_materialized_views.sql

# e. Train the analytics models (expected runs, win probability) into models/
cd backend && python -m app.analytics.train --out ../models && cd ..

# f. Precompute per-player advanced metrics
python -m etl.build_advanced_metrics
```

Each step prints what it did. After step (f) you have a fully loaded warehouse
and trained models.

> **Windows `psql` password tip:** if step (d) keeps prompting for a password,
> set it for the session first: PowerShell `$env:PGPASSWORD = "ipl"` or cmd
> `set PGPASSWORD=ipl`.

---

### 6. Run the backend

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

Leave this terminal running. Verify it works — open these in a browser:

- http://localhost:8000/health → should show `{"status":"ok", ...}`
- http://localhost:8000/docs → interactive API documentation (try any endpoint)

---

### 7. Run the frontend

Open a **second terminal**, from the project root:

```bash
cd frontend
npm install            # first time only; installs ~100 packages
npm run dev
```

It prints a local URL — open **http://localhost:5173**. The dev server proxies
`/api` to the backend on port 8000 automatically, so the two just work together.

You should see the dashboard load with KPIs, and be able to click into players,
matches (with the momentum chart), teams, venues, and seasons.

---

### Running it again later

Once set up, day-to-day you only need:

1. Make sure PostgreSQL is running (it usually starts with your OS; on Linux
   `sudo systemctl start postgresql`, on macOS open Postgres.app).
2. Terminal 1: `cd backend`, activate the venv, `uvicorn app.main:app --reload --port 8000`.
3. Terminal 2: `cd frontend`, `npm run dev`.

You do **not** repeat the data pipeline (step 5) — the data persists in
PostgreSQL. Only re-run it if you want to regenerate the dataset or you reset the
database.

---

### Running the tests

With the warehouse loaded and the venv active:

```bash
cd backend
python -m pytest -q                              # 50 tests
python -m pytest --cov=app --cov-report=term-missing   # with coverage
```

The tests that need the database skip automatically if it isn't reachable, so a
bare `pytest` never hard-fails on a fresh checkout.

---

### Troubleshooting

**`psql: command not found`** — PostgreSQL's `bin` directory isn't on your PATH.
Add it (Windows: `C:\Program Files\PostgreSQL\16\bin`; macOS Postgres.app tells
you the path), or use the full path to `psql`.

**`connection refused` / `could not connect to server`** — PostgreSQL isn't
running. Start the service (Windows: it's a Windows Service, start it from
Services or it may already be running; macOS: open Postgres.app; Linux:
`sudo systemctl start postgresql`).

**`password authentication failed for user "ipl"`** — the `.env` `DATABASE_URL`
doesn't match the role you created. Either fix the password in `.env` or re-run
the `CREATE ROLE`/`ALTER ROLE ipl WITH PASSWORD 'ipl';` in psql.

**`permission denied to create extension "pg_trgm"`** — the `ipl` role doesn't
own the database. Reconnect as the superuser and run
`ALTER DATABASE ipl_insight OWNER TO ipl;`, then retry the migration.

**`ModuleNotFoundError: No module named 'app'` or `'etl'`** — `PYTHONPATH` isn't
set for the manual commands. Set it as shown at the top of step 5, or use the
`make` targets which set it for you.

**Frontend shows errors / no data** — the backend isn't running or isn't loaded.
Confirm http://localhost:8000/health is green and that you completed the step-5
pipeline.

**Port already in use** — something else is on 8000 or 5173. Change the backend
port with `--port 8001` (and update `frontend/vite.config.ts`'s proxy target), or
the frontend with `npm run dev -- --port 5174`.
