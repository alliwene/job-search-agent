"""Delete a job-search schedule."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.principal import user_id
from job_notifier.application.schedules.ports import ScheduleManagement
from job_notifier.domain.users import AuthenticatedPrincipal


@dataclass(slots=True)
class DeleteSchedule:
    schedules: ScheduleManagement

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        schedule_id: UUID,
    ) -> None:
        await self.schedules.delete(
            user_id=user_id(principal),
            schedule_id=schedule_id,
        )
