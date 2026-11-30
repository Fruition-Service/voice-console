.DEFAULT_GOAL := help
SHELL := /bin/bash
.PHONY: help install up down deps dev worker migrate logs lint fmt typecheck test test-unit check check-log leads-import user-create web web-install

help:            ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-11s %s\n", $$1, $$2}'

install:         ## Install deps into .venv
	uv sync

up:              ## Start Postgres, Redis, api and worker in Docker
	docker compose up -d --build --wait

down:            ## Stop the Docker stack
	docker compose down

deps:            ## Start only Postgres + Redis (for make dev)
	docker compose up -d --wait postgres redis

dev:             ## Run the API on the host with hot reload
	uv run uvicorn voice_orchestrator.api.app:app --reload --port 8000

worker:          ## Run the arq worker on the host
	uv run arq voice_orchestrator.workers.worker.WorkerSettings

migrate:         ## Apply migrations to DATABASE_URL (default: local Docker Postgres)
	uv run alembic upgrade head

logs:            ## Tail Docker logs
	docker compose logs -f api worker

lint:            ## ruff lint + format check
	uv run ruff check .
	uv run ruff format --check .

fmt:             ## Auto-fix lint and format
	uv run ruff check --fix .
	uv run ruff format .

typecheck:       ## mypy (strict)
	uv run mypy

test-unit:       ## Tests that need no Docker
	uv run pytest -q -m 'not integration and not e2e'

test:            ## All tests except e2e (integration needs Docker running)
	uv run pytest -q

check: lint typecheck test  ## Everything CI runs

check-log:       ## Run make check verbosely and save the output to logs/check.log
	@mkdir -p logs
	@set -o pipefail; $(MAKE) --no-print-directory lint typecheck 2>&1 | tee logs/check.log; \
	  uv run pytest -v -rA --durations=10 --junitxml=logs/junit.xml 2>&1 | tee -a logs/check.log

user-create:     ## Create/update a console user: make user-create EMAIL=a@b.com NAME="A B" [ROLE=admin|viewer TENANTS=client-a]
	uv run python -m voice_orchestrator.cli user-create --email $(EMAIL) --name "$(NAME)" --role $(or $(ROLE),admin) --tenants "$(TENANTS)"

web-install:     ## Install the console's npm packages
	cd web && npm install

web:             ## Run the console on :3000 (API_URL defaults to http://localhost:8000)
	cd web && npm run dev -- --port 3000

leads-import:    ## Screen + import a lead file: make leads-import TENANT=client-a FILE=leads.xlsx [PACK=...]
	uv run python -m voice_orchestrator.cli leads-import --tenant $(TENANT) --file $(FILE) $(if $(PACK),--pack $(PACK))
