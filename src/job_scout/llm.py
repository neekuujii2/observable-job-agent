"""Chat-model factory and the per-run LLM call budget with retry logic.

The call budget is a simple circuit breaker: every node reads the running
``llm_calls`` counter from state, checks it against ``MAX_LLM_CALLS_PER_RUN``
before calling the model, and returns the incremented total. The graph runs
sequentially, so returning the cumulative total (not a delta) keeps the counter
correct.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import structlog
from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from job_scout.config import get_settings
from job_scout.utils.errors import LLMError
from job_scout.utils.metrics import llm_call_duration_seconds, llm_calls_total

logger = structlog.get_logger(__name__)


class LLMBudgetExceededError(RuntimeError):
    """Raised when a run would exceed ``MAX_LLM_CALLS_PER_RUN``."""


def _export_openai_key() -> None:
    """Copy the OpenAI key from settings into the environment for LangChain.

    ``pydantic-settings`` reads ``.env`` into the ``Settings`` object but does not
    export to ``os.environ``, which is where the OpenAI client looks for its key.
    """
    if os.environ.get("OPENAI_API_KEY"):
        return
    key = get_settings().openai_api_key.get_secret_value()
    if key:
        os.environ["OPENAI_API_KEY"] = key


@lru_cache(maxsize=8)
def get_chat_model(model: str, temperature: float = 0.0) -> BaseChatModel:
    """Return a cached chat model for a LangChain provider string (e.g. ``openai:gpt-4o-mini``)."""
    if model.startswith("openai:"):
        _export_openai_key()
    return init_chat_model(model, temperature=temperature)


def ensure_budget(current_calls: int, planned: int, max_calls: int) -> None:
    """Raise ``LLMBudgetExceededError`` if ``planned`` more calls would exceed ``max_calls``."""
    if current_calls + planned > max_calls:
        raise LLMBudgetExceededError(
            f"Run would make {current_calls + planned} LLM calls, exceeding MAX_LLM_CALLS_PER_RUN={max_calls}."
        )


# Retry configuration
def get_llm_retry_decorator():
    """Get retry decorator for LLM calls with exponential backoff."""
    settings = get_settings()
    return retry(
        stop=stop_after_attempt(settings.llm_max_retries + 1),
        wait=wait_exponential(multiplier=settings.llm_retry_backoff, max=60),
        retry=retry_if_exception_type((ConnectionError, TimeoutError, IOError)),
        before_sleep=lambda retry_state: logger.warning(
            "llm_retry",
            attempt=retry_state.attempt_number,
            error=str(retry_state.outcome.exception()) if retry_state.outcome.failed() else "unknown",
        ),
        reraise=True,
    )


def invoke_with_retry(model: BaseChatModel, prompt: str, **kwargs) -> Any:
    """Invoke model with retry logic and metrics (sync version)."""
    settings = get_settings()
    model_name = settings.scout_model.split(":")[-1]
    
    with llm_call_duration_seconds.labels(model=model_name, operation="invoke").time():
        retry_decorator = get_llm_retry_decorator()
        
        @retry_decorator
        def _invoke():
            return model.invoke(prompt, **kwargs)
        
        try:
            result = _invoke()
            llm_calls_total.labels(model=model_name, operation="invoke", status="success").inc()
            return result
        except Exception as exc:
            llm_calls_total.labels(model=model_name, operation="invoke", status="error").inc()
            logger.error("llm_invoke_failed", model=model_name, error=str(exc))
            raise LLMError(f"LLM invocation failed after retries: {exc}", provider=model.split(":")[0], model=model_name) from exc


async def ainvoke_with_retry(model: BaseChatModel, prompt: str, **kwargs) -> Any:
    """Invoke model with retry logic and metrics (async version)."""
    settings = get_settings()
    model_name = settings.scout_model.split(":")[-1]
    
    with llm_call_duration_seconds.labels(model=model_name, operation="invoke").time():
        retry_decorator = get_llm_retry_decorator()
        
        @retry_decorator
        async def _invoke():
            return await model.ainvoke(prompt, **kwargs)
        
        try:
            result = await _invoke()
            llm_calls_total.labels(model=model_name, operation="invoke", status="success").inc()
            return result
        except Exception as exc:
            llm_calls_total.labels(model=model_name, operation="invoke", status="error").inc()
            logger.error("llm_invoke_failed", model=model_name, error=str(exc))
            raise LLMError(f"LLM invocation failed after retries: {exc}", provider=model.split(":")[0], model=model_name) from exc