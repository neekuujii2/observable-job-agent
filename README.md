# Job Scout — Production-Ready AI Job Matching Agent

<div align="center">
  <h3>Build an AI job-matching agent, and the observability to trust it</h3>
  <p>Upload your CV (PDF). Get real job openings ranked 0–100 for fit, each with an honest explanation of what matches and where your gaps are.</p>
  <p>Master the most in-demand AI engineering skills: <strong>LLM agents (LangGraph)</strong> and <strong>LLM observability (Opik / LLMOps)</strong></p>
</div>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12+-blue.svg" alt="Python Version">
  <img src="https://img.shields.io/badge/LangGraph-1.1+-ff6f00.svg" alt="LangGraph">
  <img src="https://img.shields.io/badge/Opik-observability-6f42c1.svg" alt="Opik">
  <img src="https://img.shields.io/badge/Gradio-5+-f97316.svg" alt="Gradio">
  <img src="https://img.shields.io/badge/FastAPI-0.110+-009688.svg" alt="FastAPI">
  <img src="https://img.shields.io/badge/Docker-ready-blue.svg" alt="Docker">
  <img src="https://img.shields.io/badge/Render-deployable-46E3B7.svg" alt="Render">
  <img src="https://img.shields.io/badge/tests-35%20passing-brightgreen.svg" alt="Tests">
  <img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License">
</p>

---

## 📖 About This Project

**Job Scout** is a real, observable AI agent you run on your own machine or deploy to the cloud. Upload your CV and it extracts a structured profile, searches real job openings, and ranks each with a **fit score (0–100)** plus an honest explanation of the match and the gaps. Every LLM and tool call is traced in [Opik](https://www.comet.com/docs/opik/) from the very first run.

It is the first entry in *The Observable Job Agent*, a series that builds one agent while building the ability to see inside it: **Build → Evaluate → Self-Improve**.

> **🎯 The observability difference:** most tutorials add telemetry at the end. We don't. The agent gets instrumented *before* it gets good, so cost, latency, and quality are measurable from run one. The whole series builds on that decision.

> **The human applies. The agent never submits applications.** The bottleneck in a job hunt is the research and tailoring per application, not clicking submit. That is the part worth automating.

### 🧭 What You'll Build

- **End-to-end agent:** CV (PDF) → typed profile → LLM-driven job search → batched fit ranking → a bounded reformulation loop
- **LLM-driven tool use:** the model chooses the `search_jobs` arguments; your code executes them, and you can watch it choose in the trace
- **Full Opik tracing on every run:** a span tree per node, an auto-drawn agent graph, per-run cost, the CV attached to the trace, and versioned prompts — all from one line of code
- **A Gradio interface** with streamed progress and a run footer (cost, latency, deep link to the trace)
- **Multi-source job search** (JSearch, Adzuna, Remotive, offline cache) that runs with **zero API keys**
- **An honest baseline**: run it at scale, measure everything, document the weaknesses, and resist fixing them too early

### 📚 The Series

| Part | Focus | Outcome | Tag |
|------|-------|---------|-----|
| **1 (this repo)** | **Build** | Working agent + Gradio UI + Opik tracing from run one + a documented baseline | `phase-1` |
| 2 | Extend, then evaluate | Tailoring node (cover letter + CV suggestions) + datasets, LLM judges, and online evaluation rules | `phase-2` |
| 3 | Self-improve | Test suites, prompt optimization, and trace-driven fixes with before/after numbers | `phase-3` |

Read the deep dives on [Jam with AI](https://jamwithai.substack.com).

---

## 🚀 Quick Start

### 📋 Prerequisites

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/getting-started/installation/)** package manager (recommended) or pip
- API keys are **optional** — the app runs with none.

### ⚡ Get Started

```bash
# 1. Clone
git clone https://github.com/jamwithai/observable-job-agent
cd observable-job-agent

# 2. Install
uv sync --all-groups

# 3. Configure (all keys optional)
cp .env.example .env

# 4. Verify (no network, no credits)
make test

# 5. Launch the app, then upload a CV from data/fixture_cvs/
make app
```

**Runs with zero keys** via Remotive + a committed offline cache. Add keys when you want live international jobs, real ranking, and tracing. Every key has a free path — see [`docs/opik_setup.md`](docs/opik_setup.md).

**Default model** is `openai:gpt-4o-mini`. Swap it with one env var: `SCOUT_MODEL` (e.g. `groq:llama-3.3-70b-versatile` for free, or `ollama:llama3.2` for local). Free models correctly show $0.00 cost in Opik.

### 📊 Access Points

| Service | URL | Purpose |
|---------|-----|---------|
| **Gradio UI** | http://localhost:7860 | Upload a CV, review the profile, find ranked jobs |
| **FastAPI + Health** | http://localhost:8000 | Health checks (`/health`, `/ready`, `/live`), metrics (`/metrics`) |
| **Opik dashboard** | your Comet project | Span tree, agent graph, per-run cost, prompt library |

---

## 🏗️ Architecture

CV extraction is a preprocessing step (`job_scout.profile`) that produces a typed `Profile`; the graph takes that profile and focuses on finding jobs:

```
extract_profile(cv) → Profile ─┐
                                ▼
      START → fetch_jobs → rank_jobs → [enough good matches?]
                 ↑                            │ no
                 └──── reformulate_query ◄────┘   │ yes → END
```

- **`fetch_jobs`** is an LLM tool-calling node: the model *chooses* the `search_jobs` arguments (query, country, remote).
- **`rank_jobs`** scores postings in batches of 5, one structured-output call per batch, capped at 25 jobs.
- **`reformulate_query`** broadens the search if fewer than 5 jobs score ≥ 60, bounded to at most 2 loops. That conditional edge is what makes this an agent rather than a straight-line workflow.

The search fans out over **JSearch** (primary, city-level), **Adzuna** (international), **Remotive** (keyless remote), and a **committed offline cache**. Full walkthrough: [`docs/architecture.md`](docs/architecture.md). Adding a source: [`docs/extending_sources.md`](docs/extending_sources.md).

---

## 🐳 Docker Deployment

### Build the Image

```bash
make docker-build
# or
docker build --target runtime -t job-scout:latest .
```

### Run the Container

```bash
make docker-run
# or
docker run --rm -p 8000:8000 --env-file .env job-scout:latest
```

The container runs a **FastAPI server** (uvicorn) on port 8000 with:
- Health endpoints: `/health`, `/ready`, `/live`
- Prometheus metrics: `/metrics`
- Gradio UI mounted at `/`

### Docker Compose (Full Stack)

```bash
make docker-compose-up
# or
docker compose up -d
```

This starts:
- **app** — Job Scout API + UI
- **redis** — Caching & session storage
- **postgres** — Optional persistence
- **otel-collector** — OpenTelemetry collection
- **prometheus** — Metrics scraping
- **grafana** — Dashboards (http://localhost:3000, admin/admin)

---

## ☁️ Render Deployment (One-Click)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy)

Or manually:

1. Push this repo to GitHub
2. Connect it to [Render](https://render.com)
3. Render auto-detects `render.yaml` and provisions:
   - **Web Service** (Docker) with health checks
   - **Redis** (managed)
   - **PostgreSQL** (managed, optional)
4. Add your secrets in Render dashboard → Environment
5. Deploy!

### Required Environment Variables on Render

| Variable | Description | Required |
|----------|-------------|----------|
| `SCOUT_MODEL` | LLM provider:model (e.g. `openai:gpt-4o-mini`) | Yes* |
| `OPENAI_API_KEY` | OpenAI API key (if using OpenAI models) | Yes* |
| `OPIK_API_KEY` | Comet Opik API key | Recommended |
| `OPIK_WORKSPACE` | Your Comet workspace name | Recommended |
| `JSEARCH_API_KEY` | JSearch (OpenWebNinja) API key | Optional |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` | Adzuna API credentials | Optional |

*Required for real runs; optional for cache-only demo.

---

## 🔧 Development

### 🛠️ Technology Stack

| Component | Purpose |
|-----------|---------|
| **LangGraph** | The agent graph + conditional reformulation loop |
| **LangChain** | `init_chat_model`, LLM-driven tool calling |
| **Opik / Comet** | Observability: traces, per-run cost, versioned prompts |
| **Gradio** | Three-step wizard UI with streamed progress |
| **FastAPI** | Production API server with health checks & metrics |
| **Pydantic + pydantic-settings** | Typed schemas and configuration |
| **httpx + pypdf** | Job-source HTTP and CV reading |
| **structlog + prometheus-client** | Structured logging & metrics |
| **OpenTelemetry** | Distributed tracing & observability |
| **Job sources** | JSearch, Adzuna, Remotive, committed offline cache |

**Development tools:** uv, Ruff, Black, isort, Pytest, pre-commit, pyright, mypy.

### 🏗️ Project Structure

```
observable-job-agent/
├── src/job_scout/
│   ├── api/              # FastAPI server + health endpoints
│   ├── agents/           # LangGraph nodes (fetch, rank, reformulate)
│   ├── config/           # Settings (pydantic-settings)
│   ├── graph/            # Graph definition, state, schemas, prompts
│   ├── models/           # Data models (re-exports from graph)
│   ├── services/         # Business logic layer
│   ├── tools/            # CV reading, job search APIs
│   ├── ui/               # Gradio interface
│   ├── utils/            # Logging, metrics, error handling
│   ├── app.py            # Legacy entry point (redirects to ui)
│   ├── config.py         # Configuration
│   ├── llm.py            # LLM factory + budget
│   ├── profile.py        # CV → Profile extraction
│   ├── runner.py         # Orchestration (UI + batch)
│   └── tracing.py        # Opik instrumentation
├── scripts/              # Batch runner, snapshot jobs, generate fixtures
├── data/                 # Cached jobs JSON, fixture CVs
├── docs/                 # Architecture, Opik setup, extending sources
├── grafana/              # Grafana provisioning (datasources, dashboards)
├── tests/                # 35 tests (LLM mocked, network mocked, Opik off)
├── .github/workflows/    # CI/CD pipelines
├── Dockerfile            # Multi-stage production build
├── docker-compose.yml    # Full local stack
├── render.yaml           # Render deployment config
├── pyproject.toml        # Project config (deps, tools, coverage)
├── Makefile              # Common commands
├── .env.example          # Environment template
└── README.md             # This file
```

### 🔧 Essential Commands

```bash
make setup          # uv sync + pre-commit hooks
make app            # Launch Gradio UI (dev)
make api            # Launch FastAPI + Gradio (prod-style)
make batch          # Baseline batch (prompts for --yes)
make batch-yes      # Run batch without confirmation
make snapshot       # Rebuild data/cached_jobs.json from live sources
make fixtures       # Regenerate synthetic fixture CV PDFs
make test           # Run test suite (35 tests)
make test-cov       # Run tests with coverage report
make test-fast      # Fast tests (skip slow/integration)
make lint           # Ruff check
make format         # Ruff format + fix
make typecheck      # Pyright type check
make check          # Lint + typecheck
make docker-build   # Build Docker image
make docker-run     # Run Docker container
make docker-compose-up  # Start full stack
make docker-compose-down # Stop full stack
make clean          # Clean caches, build artifacts
make clean-docker   # Clean Docker images/containers
make check-env      # Validate required env vars
```

---

## 🧪 Testing

```bash
# Run all tests
make test

# Run with coverage
make test-cov

# Fast tests only (skip slow/integration)
make test-fast

# Verbose output
make test-verbose
```

**Test Strategy:**
- **Unit tests** (35): LLM mocked, network mocked, Opik disabled — fast & deterministic
- **Integration tests** (marked `@pytest.mark.integration`): hit real APIs — run manually with keys

---

## 📦 CI/CD Pipeline

### GitHub Actions (`.github/workflows/ci.yml`)

Runs on every push/PR to `main`/`develop`:

1. **Lint & Type Check** — ruff, black, isort, pyright
2. **Tests** — pytest with coverage (≥80% required)
3. **Docker Build** — multi-stage build, cache via GitHub Actions
4. **Container Test** — verify image starts and `/health` returns 200
5. **Security Scan** — Trivy vulnerability scan (SARIF upload)
6. **Build & Push** — on `main` branch, push to GHCR

### Render Deployment (`.github/workflows/render.yml`)

Manual or push-to-main trigger:
- Calls Render deploy hook
- Waits and verifies `/health` endpoint

---

## 📝 Configuration

### Environment Variables (`.env.example`)

```bash
# LLM (required for real runs)
SCOUT_MODEL=openai:gpt-4o-mini
SCOUT_TAILOR_MODEL=openai:gpt-4o-mini
OPENAI_API_KEY=
GROQ_API_KEY=

# Opik Observability (recommended)
OPIK_API_KEY=
OPIK_WORKSPACE=
OPIK_PROJECT_NAME=job-scout
OPIK_ENABLED=true

# Job Sources (optional — app works without any)
JSEARCH_API_KEY=
ADZUNA_APP_ID=
ADZUNA_APP_KEY=

# Guardrails
MAX_LLM_CALLS_PER_RUN=25

# Application
APP_ENV=development          # development, testing, production
HOST=0.0.0.0
PORT=8000
LOG_LEVEL=INFO

# Observability
OTEL_EXPORTER_OTLP_ENDPOINT=
LANGCHAIN_TRACING_V2=
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=

# Performance
LLM_TIMEOUT=120
LLM_MAX_RETRIES=2
LLM_RETRY_BACKOFF=1.0
RATE_LIMIT_RPM=0
```

---

## 🔒 Security

- **Secrets in env vars only** — never committed
- **`.env` in `.gitignore`** — with exceptions for `.env.example` and `.env.test`
- **`SecretStr`** in Pydantic settings — prevents accidental logging
- **Pre-commit hooks** — detect-secrets, check for private keys
- **Input validation** — PDF file validation, query sanitization
- **Non-root Docker user** — `appuser` (UID 1000)
- **Read-only filesystem** where possible
- **Security headers** — via FastAPI middleware

---

## 📈 Observability

### Structured Logging (structlog)

```python
from job_scout.utils.logging import get_logger
logger = get_logger(__name__)
logger.info("job_search_started", profile_id="123", source="jsearch")
```

Outputs JSON in production, pretty console in development.

### Prometheus Metrics (`/metrics`)

| Metric | Type | Description |
|--------|------|-------------|
| `job_scout_http_requests_total` | Counter | HTTP requests by method/endpoint/status |
| `job_scout_http_request_duration_seconds` | Histogram | Request latency |
| `job_scout_llm_calls_total` | Counter | LLM calls by model/operation/status |
| `job_scout_llm_call_duration_seconds` | Histogram | LLM latency |
| `job_scout_llm_tokens_total` | Counter | Token usage (input/output) |
| `job_scout_llm_cost_usd_total` | Counter | Estimated cost in USD |
| `job_scout_job_search_duration_seconds` | Histogram | Job search latency by source |
| `job_scout_jobs_found_total` | Counter | Jobs found by source |
| `job_scout_jobs_ranked_total` | Counter | Jobs ranked (success/error) |
| `job_scout_job_fit_score` | Histogram | Fit score distribution |
| `job_scout_reformulation_loops_total` | Counter | Query reformulation loops |
| `job_scout_profile_extractions_total` | Counter | Profile extractions |
| `job_scout_errors_total` | Counter | Errors by type/component |
| `job_scout_active_operations` | Gauge | Currently active operations |

### OpenTelemetry

- **OTLP exporter** configured via `OTEL_EXPORTER_OTLP_ENDPOINT`
- **Auto-instrumentation** for FastAPI, httpx, LangChain
- **Trace context propagation** across service boundaries

### Opik / Comet

- **Span tree** per graph node
- **Auto-drawn agent graph**
- **Per-run cost & latency**
- **Versioned prompt library** (3 prompts)
- **CV attached to trace**

### LangSmith (Optional)

Set `LANGCHAIN_TRACING_V2=true` and `LANGSMITH_API_KEY` for additional tracing.

### Grafana Dashboards

Pre-configured dashboards in `grafana/provisioning/dashboards/`:
- **Job Scout Overview** — HTTP, LLM, job search, fit scores, costs, errors

---

## ⚡ Performance

| Optimization | Implementation |
|--------------|----------------|
| **Startup** | Lazy imports, cached model factory (`lru_cache`) |
| **Memory** | Streaming graph execution, batched ranking (5 jobs/call) |
| **Imports** | Selective imports, no heavy deps at module level |
| **LLM calls** | Circuit breaker (`MAX_LLM_CALLS_PER_RUN=25`), retry with exponential backoff |
| **Parallel execution** | Async HTTP clients (httpx), concurrent source fetching |
| **Caching** | Redis for session/checkpoint storage, offline job cache |
| **Connection pooling** | httpx connection limits, Redis connection pool |
| **Docker** | Multi-stage build, `.venv` copy, layer caching |

---

## 🐛 Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| **No jobs / all `source: cache`** | No live-source keys, or network blocked | Expected; add Adzuna/JSearch keys and re-run `make snapshot` |
| **Cost shows $0.00** | Free model (Groq/Ollama) | Opik prices only OpenAI/Anthropic/Google models |
| **No traces in Opik** | `OPIK_ENABLED=false` or missing keys | Check `docs/opik_setup.md` |
| **Docker build fails** | Missing `uv.lock` or architecture mismatch | Run `uv lock` locally, ensure `linux/amd64` |
| **Health check fails** | App not ready within `start_period` | Increase `start_period` in `docker-compose.yml` |
| **Tests fail** | Missing `.env.test` or cache | Run `make test` (auto-loads test env) |

---

## 🗺️ Roadmap

- [ ] **Phase 2**: Tailoring node (cover letter + CV suggestions) + evaluation datasets
- [ ] **Phase 3**: Prompt optimization, test suites, trace-driven self-improvement
- [ ] **Async graph execution** for parallel node processing
- [ ] **PostgreSQL checkpointing** for production durability
- [ ] **Webhook callbacks** for async job processing
- [ ] **Admin API** for cache management, cost tracking
- [ ] **Multi-tenant** support with isolated Opik projects

---

## 💰 Cost

Reproducing everything in Part 1 costs **under $0.50** with API models, or is **fully free** with local models (Ollama) or free tiers. The app runs with zero keys via Remotive + the offline cache.

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.

---

<div align="center">
  <h3>🎉 Ready to build an agent you can actually trust?</h3>
  <p><strong>Clone it, <code>make app</code>, and drop in a fixture CV.</strong></p>
  <p><em>Built with love by <a href="https://www.linkedin.com/in/neeraj-kumar-b12-datascienecist/">Neeraaj Kumar</a></em></p>
</div>