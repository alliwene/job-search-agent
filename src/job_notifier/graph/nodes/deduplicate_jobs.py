"""Deduplicate normalized listings within the run and against history."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update


async def deduplicate_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Delegate conservative deduplication and retain canonical domain artifacts."""
    artifacts = runtime.context.artifacts
    try:
        artifacts.deduplication = runtime.context.services.search.deduplicate_jobs(
            artifacts.normalized_jobs,
            historical_jobs=artifacts.historical_jobs,
        )
    except Exception:
        return fatal_update(
            state,
            "deduplicate",
            error_code="deduplication_failed",
            error_message="job deduplication could not be completed",
        )
    return node_update(state, "deduplicate")
