"""Prometheus metrics for observability."""

from __future__ import annotations

from prometheus_client import Counter, Histogram, Gauge, Info

# Application info
app_info = Info("job_scout_app_info", "Application information")

# HTTP metrics
http_requests_total = Counter(
    "job_scout_http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
)

http_request_duration_seconds = Histogram(
    "job_scout_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

# LLM metrics
llm_calls_total = Counter(
    "job_scout_llm_calls_total",
    "Total LLM calls",
    ["model", "operation", "status"],
)

llm_call_duration_seconds = Histogram(
    "job_scout_llm_call_duration_seconds",
    "LLM call duration in seconds",
    ["model", "operation"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0],
)

llm_tokens_total = Counter(
    "job_scout_llm_tokens_total",
    "Total LLM tokens used",
    ["model", "type"],  # type: input, output
)

llm_cost_usd_total = Counter(
    "job_scout_llm_cost_usd_total",
    "Total LLM cost in USD",
    ["model"],
)

llm_budget_remaining = Gauge(
    "job_scout_llm_budget_remaining",
    "Remaining LLM calls in budget",
)

# Job search metrics
job_search_requests_total = Counter(
    "job_scout_job_search_requests_total",
    "Total job search requests",
    ["source", "status"],
)

job_search_duration_seconds = Histogram(
    "job_scout_job_search_duration_seconds",
    "Job search duration in seconds",
    ["source"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0],
)

jobs_found_total = Counter(
    "job_scout_jobs_found_total",
    "Total jobs found",
    ["source"],
)

jobs_ranked_total = Counter(
    "job_scout_jobs_ranked_total",
    "Total jobs ranked",
    ["status"],  # success, failed
)

job_fit_score = Histogram(
    "job_scout_job_fit_score",
    "Job fit score distribution",
    buckets=[0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100],
)

reformulation_loops_total = Counter(
    "job_scout_reformulation_loops_total",
    "Total query reformulation loops",
    ["status"],  # triggered, max_reached
)

# Profile extraction metrics
profile_extractions_total = Counter(
    "job_scout_profile_extractions_total",
    "Total profile extractions",
    ["status"],
)

profile_extraction_duration_seconds = Histogram(
    "job_scout_profile_extraction_duration_seconds",
    "Profile extraction duration in seconds",
    buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0],
)

# Cache metrics
cache_hits_total = Counter(
    "job_scout_cache_hits_total",
    "Total cache hits",
    ["cache_type"],
)

cache_misses_total = Counter(
    "job_scout_cache_misses_total",
    "Total cache misses",
    ["cache_type"],
)

# Error metrics
errors_total = Counter(
    "job_scout_errors_total",
    "Total errors",
    ["error_type", "component"],
)

# Active operations
active_operations = Gauge(
    "job_scout_active_operations",
    "Currently active operations",
    ["operation"],
)