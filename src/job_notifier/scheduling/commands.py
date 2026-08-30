"""Finite process compositions for Railway cron and trusted management CLI commands."""

from uuid import UUID

from job_notifier.config import Settings
from job_notifier.domain.models import JobSearchSchedule
from job_notifier.persistence.database import Database
from job_notifier.scheduling.dispatcher import DueScheduleDispatcher
from job_notifier.scheduling.executor import JobSearchRunExecutor, create_search_run_executor
from job_notifier.scheduling.manual import ManualRunService
from job_notifier.scheduling.models import (
    DispatchBatchResult,
    RunDispatchResult,
    ScheduleCreate,
    ScheduleUpdate,
)
from job_notifier.scheduling.service import create_schedule_service


async def dispatch_due_command(settings: Settings) -> DispatchBatchResult:
    """Run one due batch, flush trace writes, close PostgreSQL, and return."""
    database = Database(settings.database)
    executor: JobSearchRunExecutor | None = None
    try:
        executor = create_search_run_executor(settings=settings, database=database)
        schedules = create_schedule_service(database)
        dispatcher = DueScheduleDispatcher(
            schedules=schedules,
            executor=executor,
            batch_size=settings.scheduling.batch_size,
            max_concurrency=settings.scheduling.max_concurrency,
            run_timeout_seconds=settings.scheduling.run_timeout_seconds,
            claim_lease_seconds=settings.scheduling.claim_lease_seconds,
        )
        return await dispatcher.dispatch_due()
    finally:
        try:
            if executor is not None:
                executor.close()
        finally:
            await database.dispose()


async def run_now_command(settings: Settings, *, user_id: UUID) -> RunDispatchResult:
    """Execute a trusted internal manual run and close all process resources."""
    database = Database(settings.database)
    executor: JobSearchRunExecutor | None = None
    try:
        executor = create_search_run_executor(settings=settings, database=database)
        return await ManualRunService(executor=executor).run_now(user_id=user_id)
    finally:
        try:
            if executor is not None:
                executor.close()
        finally:
            await database.dispose()


async def create_schedule_command(
    settings: Settings,
    *,
    user_id: UUID,
    values: ScheduleCreate,
) -> JobSearchSchedule:
    """Create one schedule through the same application service used by the future API."""
    database = Database(settings.database)
    try:
        return await create_schedule_service(database).create(user_id=user_id, values=values)
    finally:
        await database.dispose()


async def list_schedules_command(
    settings: Settings,
    *,
    user_id: UUID,
) -> tuple[JobSearchSchedule, ...]:
    """List one user's schedules for trusted deployment bootstrapping."""
    database = Database(settings.database)
    try:
        schedules = await create_schedule_service(database).list_for_user(user_id=user_id)
        return tuple(schedules)
    finally:
        await database.dispose()


async def update_schedule_command(
    settings: Settings,
    *,
    user_id: UUID,
    schedule_id: UUID,
    values: ScheduleUpdate,
) -> JobSearchSchedule:
    """Update a schedule through the owner-scoped service boundary."""
    database = Database(settings.database)
    try:
        return await create_schedule_service(database).update(
            user_id=user_id,
            schedule_id=schedule_id,
            values=values,
        )
    finally:
        await database.dispose()


async def delete_schedule_command(
    settings: Settings,
    *,
    user_id: UUID,
    schedule_id: UUID,
) -> None:
    """Delete future schedule state while retaining historical runs."""
    database = Database(settings.database)
    try:
        await create_schedule_service(database).delete(
            user_id=user_id,
            schedule_id=schedule_id,
        )
    finally:
        await database.dispose()


__all__ = [
    "create_schedule_command",
    "delete_schedule_command",
    "dispatch_due_command",
    "list_schedules_command",
    "run_now_command",
    "update_schedule_command",
]
