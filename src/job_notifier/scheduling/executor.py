"""One execution boundary shared by scheduled and manual job-search runs."""

from typing import Protocol
from uuid import UUID

from job_notifier.config import Settings
from job_notifier.domain.enums import TriggerType
from job_notifier.graph.context import NotificationCoordinator
from job_notifier.graph.factory import create_run_context
from job_notifier.graph.state import JobSearchState
from job_notifier.observability.tracing import (
    JobSearchGraphRunner,
    create_job_search_graph_runner,
)
from job_notifier.persistence.database import Database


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
        async with create_run_context(
            settings=self._settings,
            database=self._database,
            user_id=user_id,
            search_run_id=search_run_id,
            schedule_id=schedule_id,
            trigger_type=trigger_type,
            notifications=self._notifications,
        ) as context:
            return await self._runner.run(context)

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
    return JobSearchRunExecutor(
        settings=settings,
        database=database,
        runner=create_job_search_graph_runner(settings),
        notifications=notifications,
    )


__all__ = ["JobSearchRunExecutor", "SearchRunExecutor", "create_search_run_executor"]
