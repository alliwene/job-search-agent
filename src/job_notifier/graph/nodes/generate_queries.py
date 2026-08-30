"""Generate a bounded structured provider search plan."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update


async def generate_queries(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Delegate query generation and retain only JSON-safe query values in state."""
    artifacts = runtime.context.artifacts
    profile, preferences = artifacts.require_profile()
    maximum = min(runtime.context.max_queries, preferences.max_queries_per_run)
    try:
        queries = tuple(
            await runtime.context.services.query_generator.generate(
                profile=profile,
                preferences=preferences,
                max_queries=maximum,
            )
        )[:maximum]
    except Exception:
        return fatal_update(
            state,
            "generate_queries",
            error_code="query_generation_failed",
            error_message="structured search queries could not be generated",
        )
    if not queries:
        return fatal_update(
            state,
            "generate_queries",
            error_code="no_search_queries",
            error_message="query generation returned no usable search queries",
        )
    if len({query.query_id for query in queries}) != len(queries):
        return fatal_update(
            state,
            "generate_queries",
            error_code="duplicate_query_ids",
            error_message="query generation returned duplicate query identifiers",
        )

    artifacts.queries = queries
    artifacts.queries_created_at = runtime.context.clock()
    return node_update(
        state,
        "generate_queries",
        generated_queries=[query.model_dump(mode="json") for query in queries],
    )
