"""Opik instrumentation: tracing, CV attachments, and the prompt registry.

Every run (UI or batch) is traced: a span tree per graph node, the agent graph
visualization, per-run cost, and the uploaded CV attached to the trace.

Everything here is offline-safe: with ``OPIK_ENABLED=false`` or no API key, the
functions degrade to no-ops, so tests and keyless runs work. The local prompt
constants remain the source of truth; Opik mirrors them.
"""

from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from job_scout.config import get_settings
from job_scout.graph.prompts.rank_jobs import RANK_JOBS_PROMPT, RANK_JOBS_PROMPT_NAME
from job_scout.graph.prompts.reformulate import REFORMULATE_PROMPT, REFORMULATE_PROMPT_NAME
from job_scout.profile import EXTRACT_PROFILE_PROMPT, EXTRACT_PROFILE_PROMPT_NAME
from job_scout.utils.logging import get_logger

logger = get_logger(__name__)

_CONFIGURED = False


@lru_cache(maxsize=1)
def git_sha() -> str:
    """Short git sha for trace metadata (``unknown`` outside a checkout)."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 - git resolved from PATH is intended
            capture_output=True,
            text=True,
            cwd=Path(__file__).resolve().parent,
            timeout=5,
        )
        return out.stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def configure_opik() -> bool:
    """Configure the Opik SDK once. Returns True if tracing is active."""
    global _CONFIGURED
    settings = get_settings()
    if not settings.has_opik:
        logger.debug("opik_disabled", reason="no_api_key_or_disabled")
        return False
    if _CONFIGURED:
        return True
    import opik

    opik.configure(
        api_key=settings.opik_api_key.get_secret_value(),
        workspace=settings.opik_workspace or None,
        project_name=settings.opik_project_name,
        use_local=False,
        force=True,
    )
    _CONFIGURED = True
    logger.info("opik_configured", project=settings.opik_project_name)
    return True


def get_tracer(thread_id: str, tags: list[str], metadata: dict[str, Any] | None = None):
    """Return an OpikTracer for this run, or ``None`` when tracing is disabled."""
    if not configure_opik():
        return None
    from opik.integrations.langchain import OpikTracer

    settings = get_settings()
    meta = {"git_sha": git_sha(), "model": settings.scout_model, **(metadata or {})}
    return OpikTracer(
        tags=tags,
        metadata=meta,
        thread_id=thread_id,
        project_name=settings.opik_project_name,
    )


def trace_graph(compiled_graph, tracer):
    """Wrap the compiled graph so runs are traced (auto graph viz). No-op if disabled."""
    if tracer is None:
        return compiled_graph
    from opik.integrations.langchain import track_langgraph

    return track_langgraph(compiled_graph, tracer)


def attach_cv(tracer, pdf_path: str | Path) -> None:
    """Attach the uploaded CV PDF to the run's trace (best effort, post-run)."""
    if tracer is None:
        return
    try:
        import opik

        traces = tracer.created_traces()
        if not traces:
            return
        trace_id = getattr(traces[-1], "id", None)
        if not trace_id:
            return
        settings = get_settings()
        opik.Opik().queue_attachment_upload(
            entity_type="trace",
            entity_id=trace_id,
            project_name=settings.opik_project_name,
            file_path=str(pdf_path),
            file_name=Path(pdf_path).name,
            mime_type="application/pdf",
        )
        logger.debug("cv_attached_to_trace", trace_id=trace_id, file=Path(pdf_path).name)
    except Exception:  # noqa: BLE001, S110 - attachment is a nice-to-have, never fatal
        logger.warning("cv_attachment_failed", file=str(pdf_path))


def opik_url() -> str:
    """Best-effort dashboard link for the run footer."""
    settings = get_settings()
    ws = settings.opik_workspace
    if ws:
        return f"https://www.comet.com/opik/{ws}/projects"
    return "https://www.comet.com/opik/"


_PROMPTS = [
    (EXTRACT_PROFILE_PROMPT_NAME, EXTRACT_PROFILE_PROMPT),
    (RANK_JOBS_PROMPT_NAME, RANK_JOBS_PROMPT),
    (REFORMULATE_PROMPT_NAME, REFORMULATE_PROMPT),
]


def register_prompts() -> int:
    """Register/version the prompt constants in the Opik prompt library.

    Idempotent: creating a prompt whose content is unchanged is a no-op; changed
    content creates a new version. Returns the count registered (0 if disabled).
    """
    if not configure_opik():
        return 0
    import opik

    client = opik.Opik()
    project = get_settings().opik_project_name
    count = 0
    for name, text in _PROMPTS:
        try:
            # project_name scopes the prompt to the project so it shows in the
            # project's Prompt library view; without it prompts are workspace-
            # level (project_id=None) and the project-scoped UI hides them.
            client.create_prompt(name=name, prompt=text, project_name=project)
            count += 1
        except Exception:  # noqa: BLE001, S110 - never block a run on prompt sync
            logger.warning("prompt_registration_failed", prompt=name)
            pass
    return count


# OpenTelemetry setup (optional)
def setup_otel_tracing() -> None:
    """Initialize OpenTelemetry tracing if endpoint is configured."""
    settings = get_settings()
    if not settings.otel_exporter_otlp_endpoint:
        logger.debug("otel_disabled", reason="no_endpoint_configured")
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.resources import Resource, SERVICE_NAME

        resource = Resource(attributes={
            SERVICE_NAME: "job-scout",
            "deployment.environment": settings.app_env,
        })
        provider = TracerProvider(resource=resource)
        exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint, insecure=True)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        logger.info("otel_tracing_enabled", endpoint=settings.otel_exporter_otlp_endpoint)
    except Exception as exc:  # noqa: BLE001
        logger.warning("otel_setup_failed", error=str(exc))


# LangSmith setup (optional)
def setup_langsmith() -> None:
    """Initialize LangSmith tracing if configured."""
    settings = get_settings()
    if not settings.langchain_tracing_v2 or not settings.langsmith_api_key:
        logger.debug("langsmith_disabled", reason="not_configured")
        return

    os.environ["LANGCHAIN_TRACING_V2"] = settings.langchain_tracing_v2
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    if settings.langsmith_project:
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    logger.info("langsmith_tracing_enabled", project=settings.langsmith_project)