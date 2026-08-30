"""Apply deterministic ranking and bounded selection."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update


async def select_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Rank successful scores and select the notification prefix."""
    artifacts = runtime.context.artifacts
    _, preferences = artifacts.require_profile()
    try:
        selection = runtime.context.services.scoring.rank_and_select(
            scored_jobs=artifacts.scored_jobs,
            preferences=preferences,
        )
    except Exception:
        return fatal_update(
            state,
            "rank_select",
            error_code="ranking_failed",
            error_message="job ranking and selection could not be completed",
        )
    artifacts.ranked_jobs = selection.ranked_jobs
    artifacts.selected_jobs = selection.selected_jobs
    return node_update(
        state,
        "rank_select",
        selected_job_ids=[str(item.job.id) for item in selection.selected_jobs],
    )
