"""Normalize raw listings through the Phase 3 application service."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, with_warnings


async def normalize_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Normalize each query batch while retaining query ownership off-state."""
    artifacts = runtime.context.artifacts
    normalized_jobs = []
    failures = []
    job_query_ids = {}
    try:
        for query_search in artifacts.query_searches:
            result = runtime.context.services.search.normalize_jobs(query_search.jobs)
            normalized_jobs.extend(result.jobs)
            failures.extend(result.failures)
            job_query_ids.update({job.id: query_search.query.query_id for job in result.jobs})
    except Exception:
        return fatal_update(
            state,
            "normalize",
            error_code="normalization_failed",
            error_message="job normalization could not be completed",
        )

    artifacts.normalized_jobs = tuple(normalized_jobs)
    artifacts.normalization_failures = tuple(failures)
    artifacts.job_query_ids = job_query_ids
    warnings = tuple(
        f"normalization_failed:{failure.provider}:{failure.error_code}" for failure in failures
    )
    if failures:
        artifacts.add_partial_failure("normalization_failures")
    return with_warnings(
        state,
        "normalize",
        *warnings,
        normalized_job_ids=[str(job.id) for job in normalized_jobs],
    )
