# IPL Insight Engine

Interactive cricket analytics platform built on IPL ball-by-ball data — a
normalised PostgreSQL warehouse, a validated ETL pipeline, a SQL analytics layer,
a FastAPI backend and a React frontend.

> **Build status — Milestone 1 of 6 complete.**
> The data layer is finished and verified against a live PostgreSQL 16 instance.
> Milestones 2–6 (analytics engine, API, frontend, AI, deployment) are in
> progress. See [Roadmap](#roadmap) for exactly what does and does not exist yet.

---

## What's built

| Layer | Status | Detail |
|---|---|---|
| Database schema | ✅ | 11 tables, 26 check constraints, 22 indexes, native enum types |
| Migrations | ✅ | Alembic, verified upgrade *and* downgrade from empty |
| ETL pipeline | ✅ | Extract → transform → validate → COPY load |
| Entity resolution | ✅ | Team renames, venue spellings, player aliases |
| Data quality gate | ✅ | 6 check families, fail-fast on integrity violations |
| Analytics SQL | ✅ | 9 materialized views, reconciled to source |
| Test fixture generator | ✅ | Cricket-aware simulator, no licensed data needed |
| REST API | ⬜ | Milestone 3 |
| React frontend | ⬜ | Milestone 4 |
| AI insights | ⬜ | Milestone 5 |

---

## Quick start

Requires Docker and Python 3.12.

```bash
git clone <your-repo-url> && cd ipl-insight-engine
cp .env.example .env

python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements-dev.txt

make up        # start PostgreSQL
make migrate   # create schema
make seed      # generate synthetic dataset (no licensed data required)
make etl       # extract → transform → validate → load
make views     # build the analytics materialized views
```

`make reset` runs the whole chain in one go.

### Using the real dataset

The synthetic fixture exists so the stack runs end to end without redistributing
licensed data. To use the genuine IPL data, download the ball-by-ball release
(Kaggle: *IPL Complete Dataset*, or Cricsheet) and drop the two CSVs into
`data/raw/`:

```
data/raw/matches.csv
data/raw/deliveries.csv
```

Then `make etl`. The extractor accepts the column-name variations across dataset
releases (`batsman` vs `batter`, `id` vs `match_id`, 0- vs 1-indexed overs) and
fails with a precise message if a required field is genuinely absent — it will
not silently load a table of NULLs.

Validate without a database first:

```bash
make etl-dry   # extract + transform + all quality checks, zero DB writes
```

---

## Architecture

```
data/raw/*.csv
     │
     ▼
  extract.py ──── schema contract: logical columns, many physical spellings
     │
     ▼
 normalize.py ─── entity resolution (renames merged, relocations kept distinct)
     │
     ▼
 transform.py ─── vectorised feature engineering
     │            ball_sequence · phase · cumulative state · innings rollups
     ▼
 validate.py ──── 6 check families · ERROR aborts the load, WARNING proceeds
     │
     ▼
   load.py ────── COPY FROM STDIN, single transaction, sequences resynced
     │
     ▼
 PostgreSQL ───── 11 tables → 9 materialized views
     │
     ▼
  FastAPI  →  React  (Milestones 3–4)
```

### Why these choices

**COPY over ORM inserts.** 260k deliveries. COPY skips per-row statement parsing
and round trips; the load runs in seconds rather than minutes.

**Aliases in the database, not a Python dict.** The alias→canonical mapping is
queryable, auditable, and extendable without a redeploy.

**Two deliberate denormalisations**, both documented at the column:
`deliveries.match_id` (avoids joining `innings` purely to recover the match on
the hottest access path) and `deliveries.phase` (lets phase-sliced aggregates use
an index instead of a computed predicate).

**Native enums over check-constrained text.** Every domain is small, closed and
stable; the storage saving across 260k rows is real and the type is enforced by
the database.

**Season year from the match date, not the season label.** Labels are
inconsistent across releases — `2007/08` means IPL 2008 but `2020/21` means
IPL 2020 — so parsing them yields the wrong year for at least one edition.

---

## Data integrity

The pipeline refuses to load data that fails any of these. Full detail in
[`docs/analytics-formulas.md`](docs/analytics-formulas.md).

- **Referential integrity** — every FK resolves before the database sees it
- **Innings reconciliation** — stored totals must equal a fresh sum of their own
  deliveries (a cross-table invariant no check constraint can express)
- **Sequence contiguity** — `ball_sequence` is a gapless 1..n run per innings
- **Wicket consistency** — `is_wicket` flags match the `wickets` table exactly;
  no innings exceeds 10
- **Uniqueness** and **match plausibility** — no team plays itself, no match is
  won by a non-participant

### Reconciliation results

Verified against a live PostgreSQL 16 instance:

| Check | Result |
|---|---|
| Total runs across deliveries / innings / batting views | Exact match |
| Total wickets across wickets / innings / bowling views | Exact match |
| `Σ balls_faced − Σ balls_bowled` = no-ball count | Exact match |
| `Σ runs_conceded` = total runs − byes/leg-byes | Exact match |
| Team wins = team losses = decided matches | Exact match |

The third and fourth are the interesting ones: they prove the cricket scoring
conventions (§1 of the formulas doc) are implemented correctly, not merely that
the SQL parses.

---

## Project layout

```
backend/
  app/core/       config, structured logging
  app/db/         declarative base, lazy engine, session scope
  app/models/     11 ORM models + domain enums
  alembic/        migrations
etl/              extract · normalize · transform · validate · load · pipeline
sql/              extensions + enum types, materialized views
docs/             analytics formulas, architecture
tests/fixtures/   cricket-aware synthetic data generator
```

---

## Roadmap

| Milestone | Scope | Status |
|---|---|---|
| 1 | Schema, migrations, ETL, entity resolution, analytics SQL | ✅ Complete |
| 2 | Analytics engine — expected runs, momentum, pressure, win probability, clutch, consistency | Next |
| 3 | FastAPI — REST endpoints, pagination, filtering, caching, rate limiting, OpenAPI | |
| 4 | React + TypeScript frontend — all 12 modules, Plotly, Framer Motion | |
| 5 | AI insights via Gemini — player/team/venue/match summaries, Story Mode | |
| 6 | Testing, CI, deployment (Vercel + Render + Neon), documentation | |

---

## License

MIT. The IPL datasets are licensed by their respective publishers and are **not**
redistributed in this repository.
