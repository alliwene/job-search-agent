"""Schedule-management contract consumed by API use cases."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from job_notifier.domain.schedules import JobSearchSchedule
from job_notifier.scheduling.models import ScheduleCreate, ScheduleUpdate


class ScheduleManagement(Protocol):
    async def create(self, *, user_id: UUID, values: ScheduleCreate) -> JobSearchSchedule: ...

    async def list_for_user(self, *, user_id: UUID) -> Sequence[JobSearchSchedule]: ...

    async def update(
        self,
        *,
        user_id: UUID,
        schedule_id: UUID,
        values: ScheduleUpdate,
    ) -> JobSearchSchedule: ...

    async def delete(self, *, user_id: UUID, schedule_id: UUID) -> None: ...
