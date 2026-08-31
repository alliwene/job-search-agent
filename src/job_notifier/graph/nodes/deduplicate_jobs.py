"""Deduplicate normalized listings within the run and against history."""

from collections import Counter

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update
from job_notifier.observability.stage_tracing import trace_workflow_stage


async def deduplicate_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Delegate conservative deduplication and retain canonical domain artifacts."""
    artifacts = runtime.context.artifacts
    async with trace_workflow_stage(
        "pipeline.deduplicate",
        input_schema="pipeline.deduplicate.input.v1",
        output_schema="pipeline.deduplicate.output.v1",
        inputs={
            "normalized_job_count": len(artifacts.normalized_jobs),
            "historical_job_count": len(artifacts.historical_jobs),
        },
    ) as stage:
        try:
            artifacts.deduplication = runtime.context.services.search.deduplicate_jobs(
                artifacts.normalized_jobs,
                historical_jobs=artifacts.historical_jobs,
            )
        except Exception:
            stage.add_outputs(status="failed", error_code="deduplication_failed")
            return fatal_update(
                state,
                "deduplicate",
                error_code="deduplication_failed",
                error_message="job deduplication could not be completed",
            )
        result = artifacts.require_deduplication()
        stage.add_outputs(
            status="success",
            canonical_job_count=len(result.jobs),
            duplicate_job_count=len(result.duplicates),
            historical_duplicate_count=sum(
                duplicate.matched_historical for duplicate in result.duplicates
            ),
            duplicate_reason_counts=dict(
                sorted(Counter(item.reason.value for item in result.duplicates).items())
            ),
        )
        return node_update(state, "deduplicate")
