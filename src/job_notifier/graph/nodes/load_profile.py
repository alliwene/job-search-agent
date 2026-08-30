"""Load the current personalization snapshot for one graph invocation."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update


async def load_profile(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Resolve current profile, preferences, and bounded deduplication history."""
    try:
        snapshot = await runtime.context.services.profiles.load(user_id=runtime.context.user_id)
    except Exception:
        return fatal_update(
            state,
            "load_profile",
            error_code="profile_loading_failed",
            error_message="the current user profile could not be loaded",
        )

    artifacts = runtime.context.artifacts
    artifacts.profile = snapshot.profile
    artifacts.preferences = snapshot.preferences
    artifacts.historical_jobs = snapshot.historical_jobs
    return node_update(
        state,
        "load_profile",
        profile_id=str(snapshot.profile.profile_id),
        profile_version=snapshot.profile.version,
    )
