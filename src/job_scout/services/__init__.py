"""Service layer for business logic separation."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import structlog
from job_scout.config import get_settings
from job_scout.graph import build_graph
from job_scout.graph.schemas import Profile, RankedJob
from job_scout.profile import extract_profile
from job_scout.runner import RunResult, stream_search
from job_scout.tools.cv_reader import CVReadError, extract_cv_text
from job_scout.tracing import attach_cv, get_tracer, opik_url, trace_graph
from job_scout.utils.metrics import (
    active_operations,
    job_fit_score,
    job_search_duration_seconds,
    job_search_requests_total,
    jobs_found_total,
    jobs_ranked_total,
    llm_call_duration_seconds,
    llm_calls_total,
    llm_cost_usd_total,
    llm_tokens_total,
    profile_extractions_total,
    profile_extraction_duration_seconds,
    reformulation_loops_total,
)

logger = structlog.get_logger(__name__)


@dataclass
class SearchConfig:
    """Configuration for a job search run."""
    max_llm_calls: int = 25
    timeout_seconds: float = 120.0


class JobSearchService:
    """Service for orchestrating job search operations."""
    
    def __init__(self, config: SearchConfig | None = None):
        self.config = config or SearchConfig()
        self.settings = get_settings()
        self._graph = None
    
    @property
    def graph(self):
        """Lazy-load the compiled graph."""
        if self._graph is None:
            tracer = get_tracer("service-init", ["service"])
            self._graph = trace_graph(build_graph(), tracer)
        return self._graph
    
    def search_jobs(
        self,
        cv_text: str,
        cv_path: str | None = None,
        profile: Profile | None = None,
        tags: list[str] | None = None,
        thread_id: str | None = None,
    ) -> RunResult:
        """Execute a complete job search pipeline.
        
        Args:
            cv_text: Extracted CV text
            cv_path: Path to original CV PDF (for tracing)
            profile: Pre-extracted profile (optional)
            tags: Tags for tracing
            thread_id: Thread ID for tracing continuity
            
        Returns:
            RunResult with ranked jobs and metadata
        """
        thread_id = thread_id or str(uuid4())
        tags = tags or ["api", "search"]
        
        active_operations.labels(operation="job_search").inc()
        start_time = time.time()
        
        try:
            # Extract profile if not provided
            if profile is None:
                profile = self._extract_profile(cv_text, thread_id, tags)
            
            # Run job search graph
            result = self._run_search(profile, cv_text, cv_path, thread_id, tags)
            
            # Record metrics
            duration = time.time() - start_time
            self._record_search_metrics(result, duration)
            
            return result
            
        except Exception as exc:
            logger.error("job_search_failed", error=str(exc), thread_id=thread_id)
            raise
        finally:
            active_operations.labels(operation="job_search").dec()
    
    def _extract_profile(self, cv_text: str, thread_id: str, tags: list[str]) -> Profile:
        """Extract profile from CV text with metrics."""
        start = time.time()
        try:
            profile = extract_profile(
                cv_text,
                thread_id=thread_id,
                tags=tags + ["extract"],
            )
            profile_extractions_total.labels(status="success").inc()
            return profile
        except Exception as exc:
            profile_extractions_total.labels(status="error").inc()
            raise
        finally:
            profile_extraction_duration_seconds.observe(time.time() - start)
    
    def _run_search(
        self,
        profile: Profile,
        cv_text: str,
        cv_path: str | None,
        thread_id: str,
        tags: list[str],
    ) -> RunResult:
        """Run the job search graph with metrics."""
        settings = get_settings()
        tracer = get_tracer(thread_id, tags)
        traced_graph = trace_graph(self.graph, tracer)
        
        from langchain_core.callbacks import UsageMetadataCallbackHandler
        usage_cb = UsageMetadataCallbackHandler()
        
        config = {
            "configurable": {"thread_id": thread_id},
            "callbacks": [usage_cb],
            "recursion_limit": 25,
        }
        
        result = RunResult(opik_url=opik_url(), profile=profile)
        
        try:
            for chunk in traced_graph.stream(
                {"profile": profile, "cv_text": cv_text, "selected_job_id": None},
                config=config,
                stream_mode="updates",
            ):
                for node_name, update in chunk.items():
                    self._record_node_metrics(node_name, update)
            
            final = traced_graph.get_state(config).values
            result.profile = final.get("profile")
            result.ranked_jobs = final.get("ranked_jobs", [])
            result.jobs_sources = final.get("jobs_sources", [])
            result.reformulation_count = final.get("reformulation_count", 0)
            result.n_jobs_fetched = len(final.get("jobs", []))
            result.n_jobs_ranked = len(result.ranked_jobs)
            result.errors = final.get("errors", [])
            
        except Exception as exc:
            result.failed = True
            result.error_message = f"{type(exc).__name__}: {exc}"
            logger.error("graph_execution_failed", error=str(exc), thread_id=thread_id)
            raise
        finally:
            # Record LLM usage metrics
            self._record_llm_metrics(usage_cb.usage_metadata, settings.scout_model)
            
            if cv_path:
                attach_cv(tracer, cv_path)
            if tracer:
                tracer.flush()
        
        return result
    
    def _record_node_metrics(self, node_name: str, update: dict) -> None:
        """Record metrics for a graph node execution."""
        if node_name == "fetch_jobs":
            job_search_requests_total.labels(source="graph", status="started").inc()
            jobs = update.get("jobs", [])
            jobs_found_total.labels(source="combined").inc(len(jobs))
        elif node_name == "rank_jobs":
            jobs_ranked_total.labels(status="success").inc(len(update.get("ranked_jobs", [])))
        elif node_name == "reformulate_query":
            reformulation_loops_total.labels(status="triggered").inc()
    
    def _record_search_metrics(self, result: RunResult, duration: float) -> None:
        """Record overall search metrics."""
        job_search_duration_seconds.observe(duration)
        
        if result.failed:
            job_search_requests_total.labels(source="graph", status="error").inc()
        else:
            job_search_requests_total.labels(source="graph", status="success").inc()
            
            for job in result.ranked_jobs:
                job_fit_score.observe(job.fit_score)
        
        if result.reformulation_count > 0:
            reformulation_loops_total.labels(status="max_reached" if result.reformulation_count >= 2 else "triggered").inc()
    
    def _record_llm_metrics(self, usage_metadata: dict, model: str) -> None:
        """Record LLM usage metrics from callback handler."""
        if not usage_metadata:
            return
        
        model_name = model.split(":")[-1]
        
        for provider, stats in usage_metadata.items():
            input_tokens = stats.get("input_tokens", 0)
            output_tokens = stats.get("output_tokens", 0)
            total_tokens = input_tokens + output_tokens
            
            if total_tokens > 0:
                llm_calls_total.labels(model=model_name, operation="mixed", status="success").inc()
                llm_tokens_total.labels(model=model_name, type="input").inc(input_tokens)
                llm_tokens_total.labels(model=model_name, type="output").inc(output_tokens)
                
                # Estimate cost
                cost = self._estimate_cost(input_tokens, output_tokens, model_name)
                llm_cost_usd_total.labels(model=model_name).inc(cost)
    
    def _estimate_cost(self, input_tokens: int, output_tokens: int, model: str) -> float:
        """Estimate cost in USD for token usage."""
        prices = {
            "gpt-4o-mini": (0.15, 0.60),
            "gpt-4o": (2.50, 10.00),
            "gpt-4.1-mini": (0.40, 1.60),
        }
        in_price, out_price = prices.get(model, (0.0, 0.0))
        return (input_tokens / 1_000_000 * in_price) + (output_tokens / 1_000_000 * out_price)


class ProfileService:
    """Service for profile extraction operations."""
    
    def extract(self, cv_text: str, thread_id: str | None = None, tags: list[str] | None = None) -> Profile:
        """Extract profile from CV text."""
        return extract_profile(
            cv_text,
            thread_id=thread_id,
            tags=tags or ["api", "extract"],
        )


class CVService:
    """Service for CV processing operations."""
    
    def extract_text(self, file_path: str) -> str:
        """Extract text from CV PDF."""
        return extract_cv_text(file_path)


# Singleton instances
_job_search_service: JobSearchService | None = None
_profile_service: ProfileService | None = None
_cv_service: CVService | None = None


def get_job_search_service() -> JobSearchService:
    """Get or create JobSearchService singleton."""
    global _job_search_service
    if _job_search_service is None:
        _job_search_service = JobSearchService()
    return _job_search_service


def get_profile_service() -> ProfileService:
    """Get or create ProfileService singleton."""
    global _profile_service
    if _profile_service is None:
        _profile_service = ProfileService()
    return _profile_service


def get_cv_service() -> CVService:
    """Get or create CVService singleton."""
    global _cv_service
    if _cv_service is None:
        _cv_service = CVService()
    return _cv_service