"""Error handling utilities: custom exceptions, retry logic, and graceful shutdown."""

from __future__ import annotations

import signal
import sys
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, TypeVar

import structlog
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_log,
    after_log,
)

logger = structlog.get_logger(__name__)

T = TypeVar("T")


class JobScoutError(Exception):
    """Base exception for Job Scout application errors."""
    
    def __init__(self, message: str, code: str = "JOB_SCOUT_ERROR", details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}


class ConfigurationError(JobScoutError):
    """Raised when configuration is invalid or missing."""
    
    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message, code="CONFIGURATION_ERROR", details=details)


class LLMError(JobScoutError):
    """Raised when LLM operations fail."""
    
    def __init__(self, message: str, provider: str = "", model: str = "", details: dict | None = None):
        super().__init__(message, code="LLM_ERROR", details={**(details or {}), "provider": provider, "model": model})


class JobSourceError(JobScoutError):
    """Raised when job search sources fail."""
    
    def __init__(self, message: str, source: str = "", details: dict | None = None):
        super().__init__(message, code="JOB_SOURCE_ERROR", details={**(details or {}), "source": source})


class ProfileExtractionError(JobScoutError):
    """Raised when CV/profile extraction fails."""
    
    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message, code="PROFILE_EXTRACTION_ERROR", details=details)


class BudgetExceededError(JobScoutError):
    """Raised when LLM call budget is exceeded."""
    
    def __init__(self, message: str, calls_used: int, max_calls: int, details: dict | None = None):
        super().__init__(message, code="BUDGET_EXCEEDED", details={**(details or {}), "calls_used": calls_used, "max_calls": max_calls})


class ValidationError(JobScoutError):
    """Raised when input validation fails."""
    
    def __init__(self, message: str, field: str = "", details: dict | None = None):
        super().__init__(message, code="VALIDATION_ERROR", details={**(details or {}), "field": field})


# Retry configuration
def get_retry_decorator(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Create a retry decorator with exponential backoff.
    
    Args:
        max_attempts: Maximum number of retry attempts
        base_delay: Base delay in seconds
        max_delay: Maximum delay in seconds
        exceptions: Exception types to retry on
        
    Returns:
        Configured retry decorator
    """
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=base_delay, max=max_delay),
        retry=retry_if_exception_type(exceptions),
        before=before_log(logger, "DEBUG"),
        after=after_log(logger, "DEBUG"),
        reraise=True,
    )


# Pre-configured retry decorators
llm_retry = get_retry_decorator(
    max_attempts=3,
    base_delay=1.0,
    max_delay=30.0,
    exceptions=(ConnectionError, TimeoutError, IOError),
)

http_retry = get_retry_decorator(
    max_attempts=3,
    base_delay=0.5,
    max_delay=10.0,
    exceptions=(ConnectionError, TimeoutError, IOError),
)


def with_timeout(timeout_seconds: float):
    """Decorator to add timeout to async functions.
    
    Args:
        timeout_seconds: Timeout in seconds
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            import asyncio
            try:
                return await asyncio.wait_for(func(*args, **kwargs), timeout=timeout_seconds)
            except asyncio.TimeoutError as exc:
                logger.error("function_timeout", function=func.__name__, timeout=timeout_seconds)
                raise LLMError(f"Operation timed out after {timeout_seconds}s") from exc
        return wrapper
    return decorator


# Graceful shutdown handling
class GracefulShutdown:
    """Handle graceful shutdown on SIGTERM/SIGINT."""
    
    def __init__(self):
        self.shutdown_requested = False
        self._original_sigterm = None
        self._original_sigint = None
    
    def __enter__(self):
        self._original_sigterm = signal.signal(signal.SIGTERM, self._handle_signal)
        self._original_sigint = signal.signal(signal.SIGINT, self._handle_signal)
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        signal.signal(signal.SIGTERM, self._original_sigterm)
        signal.signal(signal.SIGINT, self._original_sigint)
    
    def _handle_signal(self, signum, frame):
        logger.info("shutdown_signal_received", signal=signum)
        self.shutdown_requested = True
        sys.exit(0)
    
    def check_shutdown(self) -> bool:
        """Check if shutdown was requested."""
        return self.shutdown_requested


@contextmanager
def graceful_shutdown():
    """Context manager for graceful shutdown handling."""
    shutdown = GracefulShutdown()
    try:
        with shutdown:
            yield shutdown
    finally:
        pass


# Input validation helpers
def validate_pdf_file(file_path: str, max_size_mb: int = 50) -> None:
    """Validate uploaded PDF file.
    
    Args:
        file_path: Path to the PDF file
        max_size_mb: Maximum file size in MB
        
    Raises:
        ValidationError: If file is invalid
    """
    from pathlib import Path
    
    path = Path(file_path)
    if not path.exists():
        raise ValidationError(f"File not found: {file_path}", field="file_path")
    
    if path.suffix.lower() != ".pdf":
        raise ValidationError("File must be a PDF", field="file_path")
    
    size_mb = path.stat().st_size / (1024 * 1024)
    if size_mb > max_size_mb:
        raise ValidationError(f"File size ({size_mb:.1f}MB) exceeds limit ({max_size_mb}MB)", field="file_path")


def sanitize_query(query: str, max_length: int = 500) -> str:
    """Sanitize search query input.
    
    Args:
        query: Raw query string
        max_length: Maximum allowed length
        
    Returns:
        Sanitized query string
    """
    if not query or not query.strip():
        raise ValidationError("Query cannot be empty", field="query")
    
    # Remove potentially dangerous characters
    sanitized = "".join(c for c in query if c.isprintable() and c not in "<>&\"'")
    sanitized = sanitized.strip()[:max_length]
    
    if not sanitized:
        raise ValidationError("Query contains no valid characters", field="query")
    
    return sanitized