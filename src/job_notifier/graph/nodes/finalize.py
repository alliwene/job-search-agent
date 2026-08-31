"""Finalize the durable run summary and graph output."""

from langgraph.runtime import Runtime

from job_notifier.domain.enums import SearchRunStatus
from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, fatal_update, node_update
from job_notifier.observability.stage_tracing import trace_workflow_stage


async def finalize(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Choose terminal status and update a persisted running summary exactly once."""
    context = runtime.context
    artifacts = context.artifacts
    completed_at = context.clock()
    if state.get("error_code"):
        status = SearchRunStatus.FAILED
        error_code = state["error_code"]
        error_message = state.get("error_message")
    elif artifacts.partial_failure_codes:
        status = SearchRunStatus.PARTIAL_SUCCESS
        error_code = "partial_success"
        error_message = ",".join(artifacts.partial_failure_codes)
    else:
        status = SearchRunStatus.SUCCESS
        error_code = None
        error_message = None

    async with trace_workflow_stage(
        "pipeline.finalize",
        input_schema="pipeline.finalize.input.v1",
        output_schema="pipeline.finalize.output.v1",
        inputs={
            "requested_status": status.value,
            "persisted": artifacts.persisted,
            "notification_count": len(artifacts.notification_ids),
            "partial_failure_codes": list(artifacts.partial_failure_codes),
            "error_code": error_code,
        },
    ) as stage:
        if artifacts.persisted and artifacts.run is not None:
            final_run = artifacts.run.model_copy(
                update={
                    "completed_at": completed_at,
                    "status": status,
                    "notifications_sent": artifacts.notifications_sent,
                    "error_code": error_code,
                    "error_message": error_message,
                }
            )
            try:
                artifacts.run = await context.services.history.update_run(final_run)
            except Exception as error:
                stage.add_outputs(
                    status="failed",
                    notifications_sent=artifacts.notifications_sent,
                    error_code="run_finalization_failed",
                    error_stage="database",
                    error_type=type(error).__name__,
                )
                return fatal_update(
                    state,
                    "finalize",
                    error_code="run_finalization_failed",
                    error_message="the persisted search run could not be finalized",
                )

        stage.add_outputs(
            status=status.value,
            notifications_sent=artifacts.notifications_sent,
            error_code=error_code,
        )
        return node_update(
            state,
            "finalize",
            completed_at=completed_at.isoformat(),
            status=status.value,
        )
