"""Ownership-scoped schedule repository contract."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from job_notifier.domain.models import JobSearchSchedule


class ScheduleRepository(Protocol):
    """Multiple independent schedules per user."""

    async def add(self, schedule: JobSearchSchedule) -> None:
        """Stage a schedule."""
        ...

    async def get(self, *, user_id: UUID, schedule_id: UUID) -> JobSearchSchedule | None:
        """Return a schedule only when it belongs to the supplied user."""
        ...

    async def list_for_user(self, *, user_id: UUID) -> Sequence[JobSearchSchedule]:
        """List all schedules belonging to one user."""
        ...
