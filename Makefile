.PHONY: help up down migrate seed etl etl-dry views test lint reset
export PYTHONPATH := backend:.

help:  ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

up:        ## Start PostgreSQL
	docker compose up -d db
down:      ## Stop everything
	docker compose down
migrate:   ## Apply database migrations
	cd backend && alembic upgrade head
seed:      ## Generate the synthetic dataset (no licensed data required)
	python tests/fixtures/generate_sample_data.py --out data/raw
etl:       ## Run the full pipeline into PostgreSQL
	python -m etl.pipeline --raw-dir data/raw
etl-dry:   ## Extract + transform + validate, no database writes
	python -m etl.pipeline --dry-run --raw-dir data/raw
views:     ## Create/refresh the analytics materialized views
	psql "$${DATABASE_URL_PSQL:-postgresql://ipl:ipl@localhost:5432/ipl_insight}" -f sql/03_materialized_views.sql
test:      ## Run the test suite (needs the warehouse loaded)
	cd backend && python -m pytest -q

test-cov:  ## Run tests with a coverage report
	cd backend && python -m pytest --cov=app --cov-report=term-missing
lint:      ## Lint and type-check
	ruff check . && mypy backend/app etl
train:     ## Train analytics models (expected runs, win probability)
	cd backend && python -m app.analytics.train --out ../models
advanced:  ## Precompute per-player advanced metrics
	python -m etl.build_advanced_metrics
api:       ## Run the API (dev, autoreload)
	cd backend && uvicorn app.main:app --reload --port 8000

compose:   ## Bring up the full stack (Postgres + API + frontend) via Docker
	docker compose up --build
reset: migrate seed etl views train advanced  ## Full rebuild from scratch
