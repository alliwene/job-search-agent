"""Persist complete business history before any notification side effect."""

import logging

from langgraph.runtime import Runtime
from pydantic import ValidationError

from job_notifier.graph.context import RunContext
from job_notifier.graph.history_builder import build_search_history
from job_notifier.graph.state import JobSearchState, fatal_update, node_update

logger = logging.getLogger(__name__)


async def persist_results(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Commit one validated running history atomically through the Phase 5 service."""
    try:
        history = build_search_history(state, runtime.context)
    except Exception as error:
        reason = _validation_reason(error)
        error_code = (
            "history_validation_failed"
            if isinstance(error, ValidationError)
            else "history_build_failed"
        )
        logger.error(
            error_code,
            extra={
                "operation": "build_search_history",
                "failure_stage": "validation",
                "error_type": type(error).__name__,
                "error_reason": reason,
            },
        )
        return _history_failure_update(
            state,
            error_code=error_code,
            error_message="search-run history could not be validated",
            error_stage="validation",
            error_type=type(error).__name__,
            error_reason=reason,
        )

    try:
        await runtime.context.services.history.persist(history)
    except Exception as error:
        logger.error(
            "history_persistence_failed",
            extra={
                "operation": "persist_search_history",
                "failure_stage": "database",
                "error_type": type(error).__name__,
            },
        )
        return _history_failure_update(
            state,
            error_code="history_persistence_failed",
            error_message="search-run history could not be persisted",
            error_stage="database",
            error_type=type(error).__name__,
        )
    runtime.context.artifacts.run = history.run
    runtime.context.artifacts.persisted = True
    return node_update(state, "persist", persisted=True)


def _validation_reason(error: Exception) -> str | None:
    """Return one bounded Pydantic diagnostic without including rejected input values."""
    if not isinstance(error, ValidationError):
        return None
    errors = error.errors(include_url=False, include_context=False, include_input=False)
    if not errors:
        return None
    first = errors[0]
    location = ".".join(str(part) for part in first.get("loc", ())) or "history"
    message = str(first.get("msg", "history validation failed"))
    return f"{location}: {message}"[:500]


def _history_failure_update(
    state: JobSearchState,
    *,
    error_code: str,
    error_message: str,
    error_stage: str,
    error_type: str,
    error_reason: str | None = None,
) -> JobSearchState:
    update = fatal_update(
        state,
        "persist",
        error_code=error_code,
        error_message=error_message,
    )
    update["error_stage"] = error_stage
    update["error_type"] = error_type
    if error_reason is not None:
        update["error_reason"] = error_reason
    return update
