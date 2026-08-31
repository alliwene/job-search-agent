"""Apply deterministic hard filters before any semantic scoring."""

from collections import Counter

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update
from job_notifier.observability.stage_tracing import trace_workflow_stage


async def hard_filter_jobs(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Filter every current canonical job through the Phase 4 service."""
    artifacts = runtime.context.artifacts
    _, preferences = artifacts.require_profile()
    canonical_jobs = artifacts.require_deduplication().jobs
    async with trace_workflow_stage(
        "pipeline.filter",
        input_schema="pipeline.filter.input.v1",
        output_schema="pipeline.filter.output.v1",
        inputs={"canonical_job_count": len(canonical_jobs)},
    ) as stage:
        try:
            artifacts.filter_decisions = runtime.context.services.scoring.hard_filter(
                jobs=canonical_jobs,
                preferences=preferences,
            )
        except Exception:
            stage.add_outputs(status="failed", error_code="hard_filter_failed")
            return fatal_update(
                state,
                "filter",
                error_code="hard_filter_failed",
                error_message="deterministic job filtering could not be completed",
            )
        accepted = tuple(
            decision for decision in artifacts.filter_decisions if decision.result.accepted
        )
        rejection_reasons = Counter(
            reason
            for decision in artifacts.filter_decisions
            if not decision.result.accepted
            for reason in decision.result.reasons
        )
        stage.add_outputs(
            status="success",
            accepted_job_count=len(accepted),
            rejected_job_count=len(artifacts.filter_decisions) - len(accepted),
            rejection_reason_counts=dict(sorted(rejection_reasons.items())),
        )
        return node_update(
            state,
            "filter",
            candidate_job_ids=[str(decision.job.id) for decision in accepted],
        )
