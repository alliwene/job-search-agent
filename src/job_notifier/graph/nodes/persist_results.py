"""Persist complete business history before any notification side effect."""

import logging

from langgraph.runtime import Runtime
from pydantic import ValidationError

from job_notifier.graph.context import RunContext
from job_notifier.graph.history_builder import build_search_history
from job_notifier.graph.state import JobSearchState, fatal_update, node_update
from job_notifier.observability.stage_tracing import trace_workflow_stage

logger = logging.getLogger(__name__)


async def persist_results(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Commit one validated running history atomically through the Phase 5 service."""
    artifacts = runtime.context.artifacts
    deduplication = artifacts.deduplication
    async with trace_workflow_stage(
        "pipeline.persist",
        input_schema="pipeline.persist.input.v1",
        output_schema="pipeline.persist.output.v1",
        inputs={
            "query_count": len(artifacts.queries),
            "provider_run_count": sum(
                len(search.provider_outcomes) for search in artifacts.query_searches
            ),
            "normalized_job_count": len(artifacts.normalized_job_occurrences),
            "canonical_job_count": len(deduplication.jobs) if deduplication else 0,
            "scored_job_count": len(artifacts.scored_jobs),
            "selected_job_count": len(artifacts.selected_jobs),
        },
    ) as stage:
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
            stage.add_outputs(
                status="failed",
                persisted=False,
                error_code=error_code,
                error_stage="validation",
                error_type=type(error).__name__,
                error_reason=reason,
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
            stage.add_outputs(
                status="failed",
                persisted=False,
                error_code="history_persistence_failed",
                error_stage="database",
                error_type=type(error).__name__,
            )
            return _history_failure_update(
                state,
                error_code="history_persistence_failed",
                error_message="search-run history could not be persisted",
                error_stage="database",
                error_type=type(error).__name__,
            )
        artifacts.run = history.run
        artifacts.persisted = True
        stage.add_outputs(status="success", persisted=True)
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
