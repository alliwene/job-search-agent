"""Semantically score eligible jobs through the Phase 4 service."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, with_warnings
from job_notifier.observability.stage_tracing import trace_workflow_stage


async def score_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Score candidates with per-job failure isolation owned by the service."""
    artifacts = runtime.context.artifacts
    profile, preferences = artifacts.require_profile()
    accepted_job_count = sum(decision.result.accepted for decision in artifacts.filter_decisions)
    async with trace_workflow_stage(
        "pipeline.score",
        input_schema="pipeline.score.input.v1",
        output_schema="pipeline.score.output.v1",
        inputs={"accepted_job_count": accepted_job_count},
    ) as stage:
        try:
            result = await runtime.context.services.scoring.score_jobs(
                filter_decisions=artifacts.filter_decisions,
                profile=profile,
                preferences=preferences,
            )
        except Exception:
            stage.add_outputs(status="failed", error_code="scoring_failed")
            return fatal_update(
                state,
                "score",
                error_code="scoring_failed",
                error_message="job scoring could not be completed",
            )
        artifacts.scored_jobs = result.scored_jobs
        artifacts.scoring_failures = result.failures
        if result.failures:
            artifacts.add_partial_failure("scoring_failures")
        scores = tuple(item.score.total_score for item in result.scored_jobs)
        failure_code_counts: dict[str, int] = {}
        for failure in result.failures:
            failure_code_counts[failure.error_code] = (
                failure_code_counts.get(failure.error_code, 0) + 1
            )
        stage.add_outputs(
            status="partial_success" if result.failures else "success",
            scored_job_count=len(result.scored_jobs),
            scoring_failure_count=len(result.failures),
            failure_code_counts=dict(sorted(failure_code_counts.items())),
            score_min=min(scores) if scores else None,
            score_max=max(scores) if scores else None,
            score_average=round(sum(scores) / len(scores), 2) if scores else None,
        )
        return with_warnings(
            state,
            "score",
            *(
                f"scoring_failed:{failure.job_id}:{failure.error_code}"
                for failure in result.failures
            ),
            scored_job_ids=[str(item.job.id) for item in result.scored_jobs],
        )
