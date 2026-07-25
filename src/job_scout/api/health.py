"""Health check endpoints for Kubernetes/Render readiness and liveness probes."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from job_scout.config import get_settings
from job_scout.utils.logging import get_logger

router = APIRouter(tags=["health"])
logger = get_logger(__name__)

START_TIME = time.time()


class HealthResponse(BaseModel):
    """Health check response model."""
    status: str
    version: str = "0.1.0"
    uptime_seconds: float
    environment: str
    checks: dict[str, Any]


class ReadyResponse(BaseModel):
    """Readiness check response model."""
    ready: bool
    checks: dict[str, bool]


class LiveResponse(BaseModel):
    """Liveness check response model."""
    alive: bool
    uptime_seconds: float


@dataclass
class ServiceCheck:
    """Result of a service health check."""
    name: str
    healthy: bool
    details: str = ""


def check_opik() -> ServiceCheck:
    """Check if Opik tracing is configured and reachable."""
    settings = get_settings()
    if not settings.opik_enabled or not settings.opik_api_key.get_secret_value():
        return ServiceCheck(name="opik", healthy=True, details="disabled")
    try:
        import opik
        opik.Opik()
        return ServiceCheck(name="opik", healthy=True, details="configured")
    except Exception as exc:
        return ServiceCheck(name="opik", healthy=False, details=str(exc))


def check_llm_provider() -> ServiceCheck:
    """Check if LLM provider is configured."""
    settings = get_settings()
    model = settings.scout_model
    if model.startswith("openai:") and not settings.openai_api_key.get_secret_value():
        return ServiceCheck(name="llm", healthy=False, details="OPENAI_API_KEY not set")
    if model.startswith("groq:") and not settings.groq_api_key.get_secret_value():
        return ServiceCheck(name="llm", healthy=False, details="GROQ_API_KEY not set")
    if model.startswith("ollama:"):
        return ServiceCheck(name="llm", healthy=True, details="ollama (local)")
    return ServiceCheck(name="llm", healthy=True, details=f"configured: {model}")


def check_job_sources() -> ServiceCheck:
    """Check if at least one job source is available."""
    settings = get_settings()
    sources = []
    if settings.has_jsearch:
        sources.append("jsearch")
    if settings.has_adzuna:
        sources.append("adzuna")
    sources.append("remotive")  # always available (keyless)
    sources.append("cache")     # always available (local file)
    return ServiceCheck(name="job_sources", healthy=True, details=f"available: {', '.join(sources)}")


def check_cache_file() -> ServiceCheck:
    """Check if the offline cache file exists."""
    from pathlib import Path
    cache_path = Path(__file__).resolve().parent.parent.parent.parent / "data" / "cached_jobs.json"
    if cache_path.exists():
        return ServiceCheck(name="cache_file", healthy=True, details=f"found: {cache_path}")
    return ServiceCheck(name="cache_file", healthy=False, details=f"missing: {cache_path}")


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Comprehensive health check endpoint.
    
    Returns overall service health including dependency checks.
    Used by Render and Kubernetes for health monitoring.
    """
    settings = get_settings()
    uptime = time.time() - START_TIME

    # Run all checks
    checks = [
        check_llm_provider(),
        check_job_sources(),
        check_cache_file(),
        check_opik(),
    ]

    all_healthy = all(c.healthy for c in checks)
    check_details = {c.name: {"healthy": c.healthy, "details": c.details} for c in checks}

    status = "healthy" if all_healthy else "degraded"

    return HealthResponse(
        status=status,
        uptime_seconds=round(uptime, 2),
        environment=settings.app_env,
        checks=check_details,
    )


@router.get("/ready", response_model=ReadyResponse)
async def readiness_check():
    """Readiness check endpoint.
    
    Returns true if the service is ready to accept traffic.
    Used by Kubernetes/Render to determine if pod should receive requests.
    """
    checks = [
        ("llm_provider", check_llm_provider().healthy),
        ("job_sources", check_job_sources().healthy),
        ("cache_file", check_cache_file().healthy),
    ]

    ready = all(healthy for _, healthy in checks)
    check_dict = {name: healthy for name, healthy in checks}

    if not ready:
        logger.warning("readiness_check_failed", checks=check_dict)
        raise HTTPException(status_code=503, detail="Service not ready")

    return ReadyResponse(ready=True, checks=check_dict)


@router.get("/live", response_model=LiveResponse)
async def liveness_check():
    """Liveness check endpoint.
    
    Returns true if the service is alive (not deadlocked/crashed).
    Used by Kubernetes to determine if pod should be restarted.
    """
    uptime = time.time() - START_TIME
    return LiveResponse(alive=True, uptime_seconds=round(uptime, 2))


@router.get("/health/startup")
async def startup_check():
    """Startup probe endpoint for slow-starting applications."""
    return {"started": True, "message": "Application startup complete"}