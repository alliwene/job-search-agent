"""Coordinate idempotent downstream notification delivery."""

from langgraph.runtime import Runtime

from job_notifier.graph.context import RunContext
from job_notifier.graph.state import JobSearchState, node_update, with_warnings
from job_notifier.observability.boundaries import send_notification


async def notify(
    state: JobSearchState,
    runtime: Runtime[RunContext],
) -> JobSearchState:
    """Delegate notification construction and delivery after durable persistence."""
    context = runtime.context
    artifacts = context.artifacts
    coordinator = context.services.notifications
    if coordinator is None:
        artifacts.add_partial_failure("notification_unavailable")
        return with_warnings(
            state,
            "notify",
            "notification_unavailable",
            notification_status="unavailable",
        )
    try:
        dispatch = await send_notification(
            coordinator,
            user_id=context.user_id,
            search_run_id=context.search_run_id,
            selected_jobs=artifacts.selected_jobs,
        )
    except Exception:
        artifacts.add_partial_failure("notification_failed")
        return with_warnings(
            state,
            "notify",
            "notification_failed",
            notification_status="failed",
        )

    artifacts.notification_ids = dispatch.notification_ids
    artifacts.notifications_sent = dispatch.sent_count
    status = "already_sent" if dispatch.already_sent else "sent"
    return node_update(
        state,
        "notify",
        notification_ids=[str(item) for item in dispatch.notification_ids],
        notification_status=status,
    )
