"""Traceable helpers for service boundaries without concrete adapters."""

from collections.abc import Sequence
from uuid import UUID

from job_notifier.graph.context import (
    NotificationCoordinator,
    NotificationDispatch,
)
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    safe_notification_inputs,
    safe_notification_output,
)
from job_notifier.scoring.models import ScoredJob


@trace_boundary(
    name="notification.send",
    run_type="tool",
    process_inputs=safe_notification_inputs,
    process_outputs=safe_notification_output,
)
async def send_notification(
    coordinator: NotificationCoordinator,
    *,
    user_id: UUID,
    search_run_id: UUID,
    selected_jobs: Sequence[ScoredJob],
) -> NotificationDispatch:
    """Invoke a channel-neutral coordinator inside a privacy-safe child span."""
    return await coordinator.notify(
        user_id=user_id,
        search_run_id=search_run_id,
        selected_jobs=selected_jobs,
    )
