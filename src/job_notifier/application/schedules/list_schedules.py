"""List the authenticated user's schedules."""

from dataclasses import dataclass

from job_notifier.application.principal import user_id
from job_notifier.application.schedules.ports import ScheduleManagement
from job_notifier.domain.schedules import JobSearchSchedule
from job_notifier.domain.users import AuthenticatedPrincipal


@dataclass(slots=True)
class ListSchedules:
    schedules: ScheduleManagement

    async def execute(self, *, principal: AuthenticatedPrincipal) -> list[JobSearchSchedule]:
        schedules = await self.schedules.list_for_user(user_id=user_id(principal))
        return list(schedules)
