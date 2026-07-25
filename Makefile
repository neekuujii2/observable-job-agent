.DEFAULT_GOAL := help

# Self-documenting help: any target with a `## comment` is listed.
.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------------------
# Setup & Installation
# ---------------------------------------------------------------------------
.PHONY: install
install: ## Install all dependencies (production + dev) with uv
	uv sync --all-groups

.PHONY: install-prod
install-prod: ## Install only production dependencies
	uv sync --frozen --no-dev

.PHONY: pre-commit
pre-commit: ## Install pre-commit hooks
	uv run pre-commit install
	uv run pre-commit install --hook-type commit-msg

# ---------------------------------------------------------------------------
# Development
# ---------------------------------------------------------------------------
.PHONY: app
app: ## Launch the Gradio app (development)
	uv run python -m job_scout.ui.app

.PHONY: api
api: ## Launch the FastAPI server with Gradio mounted (production-style)
	uv run uvicorn job_scout.api.server:app --host 0.0.0.0 --port 8000 --reload

.PHONY: batch
batch: ## Run the baseline batch (prompts for --yes cost confirmation)
	uv run python scripts/run_batch.py

.PHONY: batch-yes
batch-yes: ## Run the baseline batch without confirmation
	uv run python scripts/run_batch.py --yes

.PHONY: snapshot
snapshot: ## Rebuild data/cached_jobs.json from live sources
	uv run python scripts/snapshot_jobs.py

.PHONY: fixtures
fixtures: ## Regenerate the synthetic fixture CV PDFs
	uv run python scripts/generate_fixture_cvs.py

# ---------------------------------------------------------------------------
# Code Quality
# ---------------------------------------------------------------------------
.PHONY: lint
lint: ## Lint with ruff
	uv run ruff check .

.PHONY: format
format: ## Format with ruff (format + fix)
	uv run ruff format .
	uv run ruff check --fix .

.PHONY: typecheck
typecheck: ## Type check with pyright
	uv run pyright

.PHONY: check
check: lint typecheck ## Run all static checks (lint + typecheck)

# ---------------------------------------------------------------------------
# Testing
# ---------------------------------------------------------------------------
.PHONY: test
test: ## Run the test suite
	uv run pytest

.PHONY: test-cov
test-cov: ## Run tests with coverage report
	uv run pytest --cov=job_scout --cov-report=term-missing --cov-report=html

.PHONY: test-verbose
test-verbose: ## Run tests with verbose output
	uv run pytest -v

.PHONY: test-fast
test-fast: ## Run tests excluding slow and integration tests
	uv run pytest -m "not slow and not integration"

# ---------------------------------------------------------------------------
# Docker
# ---------------------------------------------------------------------------
.PHONY: docker-build
docker-build: ## Build the Docker image
	docker build --target runtime -t job-scout:latest .

.PHONY: docker-build-dev
docker-build-dev: ## Build the Docker image (development target)
	docker build --target builder -t job-scout:dev .

.PHONY: docker-run
docker-run: ## Run the Docker container
	docker run --rm -p 8000:8000 --env-file .env job-scout:latest

.PHONY: docker-compose-up
docker-compose-up: ## Start all services with docker-compose
	docker compose up -d

.PHONY: docker-compose-down
docker-compose-down: ## Stop all services
	docker compose down

.PHONY: docker-compose-logs
docker-compose-logs: ## View docker-compose logs
	docker compose logs -f

.PHONY: docker-compose-ps
docker-compose-ps: ## Show docker-compose service status
	docker compose ps

.PHONY: docker-health
docker-health: ## Check Docker container health
	curl -f http://localhost:8000/health

# ---------------------------------------------------------------------------
# Deployment
# ---------------------------------------------------------------------------
.PHONY: render-deploy
render-deploy: ## Deploy to Render (requires RENDER_DEPLOY_HOOK_URL secret)
	@if [ -z "$$RENDER_DEPLOY_HOOK_URL" ]; then \
		echo "Error: RENDER_DEPLOY_HOOK_URL not set"; \
		exit 1; \
	fi
	curl -X POST "$$RENDER_DEPLOY_HOOK_URL"

.PHONY: render-logs
render-logs: ## View Render service logs (requires render CLI)
	render logs --service job-scout --tail 100

# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------
.PHONY: clean
clean: ## Clean up build artifacts, caches, and temporary files
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage htmlcov
	rm -rf build dist *.egg-info
	rm -rf .venv .venv3
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete

.PHONY: clean-docker
clean-docker: ## Clean Docker images and containers
	docker compose down -v --remove-orphans
	docker image prune -f
	docker builder prune -f

.PHONY: env-example
env-example: ## Copy .env.example to .env (for local development)
	cp -n .env.example .env

.PHONY: check-env
check-env: ## Validate required environment variables are set
	@echo "Checking required environment variables..."
	@for var in SCOUT_MODEL OPENAI_API_KEY; do \
		if [ -z "$${!var}" ]; then \
			echo "  \033[31mMISSING\033[0m: $$var"; \
		else \
			echo "  \033[32mOK\033[0m: $$var"; \
		fi; \
	done

.PHONY: generate-secrets
generate-secrets: ## Generate a .secrets.baseline for pre-commit detect-secrets
	uv run detect-secrets scan > .secrets.baseline