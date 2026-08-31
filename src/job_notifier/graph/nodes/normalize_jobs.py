"""Normalize raw listings through the Phase 3 application service."""

from collections import Counter

from langgraph.runtime import Runtime

from job_notifier.graph.artifacts import NormalizedJobOccurrence
from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, with_warnings
from job_notifier.observability.stage_tracing import trace_workflow_stage


async def normalize_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Normalize each query batch while retaining query ownership off-state."""
    artifacts = runtime.context.artifacts
    async with trace_workflow_stage(
        "pipeline.normalize",
        input_schema="pipeline.normalize.input.v1",
        output_schema="pipeline.normalize.output.v1",
        inputs={
            "raw_job_count": sum(len(search.jobs) for search in artifacts.query_searches),
            "query_count": len(artifacts.query_searches),
            "provider_run_count": sum(
                len(search.provider_outcomes) for search in artifacts.query_searches
            ),
        },
    ) as stage:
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
            stage.add_outputs(status="failed", error_code="normalization_failed")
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
        stage.add_outputs(
            status="partial_success" if failures else "success",
            normalized_job_count=len(occurrences),
            normalization_failure_count=len(failures),
            failure_code_counts=dict(
                sorted(Counter(failure.error_code for failure in failures).items())
            ),
        )
        return with_warnings(
            state,
            "normalize",
            *warnings,
            normalized_job_ids=[str(occurrence.job.id) for occurrence in occurrences],
        )
