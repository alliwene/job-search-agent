"""Normalize raw listings through the Phase 3 application service."""

from langgraph.runtime import Runtime

from job_notifier.graph.artifacts import NormalizedJobOccurrence
from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, with_warnings


async def normalize_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Normalize each query batch while retaining query ownership off-state."""
    artifacts = runtime.context.artifacts
    occurrences = []
    failures = []
    try:
        for query_search in artifacts.query_searches:
            result = runtime.context.services.search.normalize_jobs(query_search.jobs)
            occurrences.extend(
                NormalizedJobOccurrence(
                    query_id=query_search.query.query_id,
                    job=job,
                )
                for job in result.jobs
            )
            failures.extend(result.failures)
    except Exception:
        return fatal_update(
            state,
            "normalize",
            error_code="normalization_failed",
            error_message="job normalization could not be completed",
        )

    artifacts.normalized_job_occurrences = tuple(occurrences)
    artifacts.normalization_failures = tuple(failures)
    warnings = tuple(
        f"normalization_failed:{failure.provider}:{failure.error_code}" for failure in failures
    )
    if failures:
        artifacts.add_partial_failure("normalization_failures")
    return with_warnings(
        state,
        "normalize",
        *warnings,
        normalized_job_ids=[str(occurrence.job.id) for occurrence in occurrences],
    )
