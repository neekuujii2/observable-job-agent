"""FastAPI server with health endpoints and Gradio mounting."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import make_asgi_app

from job_scout.config import get_settings
from job_scout.ui.app import build_app
from job_scout.utils.logging import configure_logging, get_logger
from job_scout.utils.metrics import http_requests_total, http_request_duration_seconds

logger = get_logger(__name__)

START_TIME = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    settings = get_settings()
    
    # Configure logging
    configure_logging(
        level=settings.log_level,
        json_output=settings.is_production,
        service_name="job-scout",
    )
    
    logger.info("application_startup", environment=settings.app_env)
    
    yield
    
    logger.info("application_shutdown")


def create_app() -> FastAPI:
    """Create the FastAPI application with all routes and middleware."""
    settings = get_settings()
    
    app = FastAPI(
        title="Job Scout API",
        description="Observable AI Job Matching Agent",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.is_development else ["https://yourdomain.com"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Request ID and metrics middleware
    @app.middleware("http")
    async def add_request_id_and_metrics(request: Request, call_next):
        import uuid
        request_id = request.headers.get("x-request-id", uuid.uuid4().hex[:8])
        
        # Add request ID to context
        from structlog.contextvars import bind_contextvars, clear_contextvars
        bind_contextvars(request_id=request_id)
        
        start_time = time.time()
        try:
            response = await call_next(request)
            duration = time.time() - start_time
            
            # Record metrics
            http_requests_total.labels(
                method=request.method,
                endpoint=request.url.path,
                status=response.status_code,
            ).inc()
            http_request_duration_seconds.labels(
                method=request.method,
                endpoint=request.url.path,
            ).observe(duration)
            
            response.headers["x-request-id"] = request_id
            return response
        except Exception as exc:
            duration = time.time() - start_time
            http_requests_total.labels(
                method=request.method,
                endpoint=request.url.path,
                status=500,
            ).inc()
            http_request_duration_seconds.labels(
                method=request.method,
                endpoint=request.url.path,
            ).observe(duration)
            logger.error("request_failed", error=str(exc), path=request.url.path)
            raise
        finally:
            clear_contextvars()
    
    # Exception handlers
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error("unhandled_exception", error=str(exc), path=request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error", "request_id": request.headers.get("x-request-id")},
        )
    
    # Health endpoints
    from job_scout.api.health import router as health_router
    app.include_router(health_router, prefix="", tags=["health"])
    
    # Prometheus metrics endpoint
    metrics_app = make_asgi_app()
    app.mount("/metrics", metrics_app)
    
    # Mount Gradio app
    gradio_app = build_app()
    app = gradio_app.mount_gradio_app(app, path="/")
    
    return app


# Create the app instance
app = create_app()


if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    uvicorn.run(
        "job_scout.api.server:app",
        host=settings.host,
        port=settings.port,
        reload=settings.is_development,
        log_level=settings.log_level.lower(),
    )