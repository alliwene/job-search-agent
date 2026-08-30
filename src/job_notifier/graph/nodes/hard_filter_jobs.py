"""Apply deterministic hard filters before any semantic scoring."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update


async def hard_filter_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Filter every current canonical job through the Phase 4 service."""
    artifacts = runtime.context.artifacts
    _, preferences = artifacts.require_profile()
    try:
        artifacts.filter_decisions = runtime.context.services.scoring.hard_filter(
            jobs=artifacts.require_deduplication().jobs,
            preferences=preferences,
        )
    except Exception:
        return fatal_update(
            state,
            "filter",
            error_code="hard_filter_failed",
            error_message="deterministic job filtering could not be completed",
        )
    return node_update(
        state,
        "filter",
        candidate_job_ids=[
            str(decision.job.id)
            for decision in artifacts.filter_decisions
            if decision.result.accepted
        ],
    )
