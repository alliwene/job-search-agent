"""Persist complete business history before any notification side effect."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.history_builder import build_search_history
from job_notifier.graph.state import JobSearchState, fatal_update, node_update


async def persist_results(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Commit one validated running history atomically through the Phase 5 service."""
    try:
        history = build_search_history(state, runtime.context)
        await runtime.context.services.history.persist(history)
    except Exception:
        return fatal_update(
            state,
            "persist",
            error_code="history_persistence_failed",
            error_message="search-run history could not be persisted",
        )
    runtime.context.artifacts.run = history.run
    runtime.context.artifacts.persisted = True
    return node_update(state, "persist", persisted=True)
