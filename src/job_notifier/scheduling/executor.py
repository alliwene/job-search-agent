"""One execution boundary shared by scheduled and manual job-search runs."""

import logging
from typing import Protocol
from uuid import UUID

from job_notifier.config import Settings
from job_notifier.domain.enums import TriggerType
from job_notifier.graph.context import NotificationCoordinator
from job_notifier.graph.factory import create_run_context
from job_notifier.graph.state import JobSearchState
from job_notifier.notifications.factory import create_notification_coordinator
from job_notifier.observability.tracing import (
    JobSearchGraphRunner,
    create_job_search_graph_runner,
)
from job_notifier.observability.usage import collect_llm_usage
from job_notifier.persistence.database import Database
from job_notifier.persistence.usage import persist_run_usage


class SearchRunExecutor(Protocol):
    """Invoke the single reusable graph from any trusted trigger."""

    async def execute(
        self,
        *,
        user_id: UUID,
        search_run_id: UUID,
        schedule_id: UUID | None,
        trigger_type: TriggerType,
    ) -> JobSearchState:
        """Execute one identified workflow invocation."""
        ...


class JobSearchRunExecutor:
    """Production graph composition shared by the cron worker and management API."""

    def __init__(
        self,
        *,
        settings: Settings,
        database: Database,
        runner: JobSearchGraphRunner,
        notifications: NotificationCoordinator | None = None,
    ) -> None:
        self._settings = settings
        self._database = database
        self._runner = runner
        self._notifications = notifications

    async def execute(
        self,
        *,
        user_id: UUID,
        search_run_id: UUID,
        schedule_id: UUID | None,
        trigger_type: TriggerType,
    ) -> JobSearchState:
        """Build run-scoped clients and invoke the exact same graph for every trigger."""
        logger = logging.getLogger(self._settings.service_name)
        state: JobSearchState | None = None
        with collect_llm_usage(self._settings.cost_guards) as usage:
            try:
                async with create_run_context(
                    settings=self._settings,
                    database=self._database,
                    user_id=user_id,
                    search_run_id=search_run_id,
                    schedule_id=schedule_id,
                    trigger_type=trigger_type,
                    notifications=self._notifications,
                ) as context:
                    state = await self._runner.run(context)
                    return state
            finally:
                snapshot = usage.snapshot()
                try:
                    persisted = await persist_run_usage(
                        self._database,
                        user_id=user_id,
                        search_run_id=search_run_id,
                        usage=snapshot,
                    )
                except Exception:
                    persisted = False
                    logger.warning(
                        "search_run_usage_persistence_failed",
                        extra={
                            "operation": "persist_run_usage",
                            "user_id": str(user_id),
                            "search_run_id": str(search_run_id),
                        },
                    )
                logger.info(
                    "search_run_usage",
                    extra={
                        "operation": "search_run_usage",
                        "user_id": str(user_id),
                        "search_run_id": str(search_run_id),
                        "status": state.get("status", "failed") if state else "failed",
                        "llm_calls": snapshot.calls,
                        "llm_errors": snapshot.errors,
                        "llm_duration_ms": snapshot.duration_ms,
                        "llm_input_tokens": snapshot.input_tokens,
                        "llm_output_tokens": snapshot.output_tokens,
                        "llm_total_tokens": snapshot.total_tokens,
                        "llm_estimated_cost_microusd": snapshot.estimated_cost_microusd,
                        "llm_budget_exceeded": snapshot.budget_exceeded,
                        "usage_persisted": persisted,
                    },
                )

    def close(self) -> None:
        """Flush tracing resources owned by the process-level runner."""
        self._runner.close()


def create_search_run_executor(
    *,
    settings: Settings,
    database: Database,
    notifications: NotificationCoordinator | None = None,
) -> JobSearchRunExecutor:
    """Compose a process-level executor for CLI or worker use."""
    selected_notifications = notifications or create_notification_coordinator(
        settings=settings,
        database=database,
    )
    return JobSearchRunExecutor(
        settings=settings,
        database=database,
        runner=create_job_search_graph_runner(settings),
        notifications=selected_notifications,
    )


__all__ = ["JobSearchRunExecutor", "SearchRunExecutor", "create_search_run_executor"]
