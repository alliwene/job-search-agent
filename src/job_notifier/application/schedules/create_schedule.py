"""Create a job-search schedule."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.principal import user_id
from job_notifier.application.schedules.ports import ScheduleManagement
from job_notifier.domain.schedules import JobSearchSchedule
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.scheduling.models import ScheduleCreate


@dataclass(slots=True)
class CreateSchedule:
    schedules: ScheduleManagement

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        profile_id: UUID,
        timezone: str,
        local_cron_expression: str,
        enabled: bool,
    ) -> JobSearchSchedule:
        return await self.schedules.create(
            user_id=user_id(principal),
            values=ScheduleCreate(
                profile_id=profile_id,
                timezone=timezone,
                local_cron_expression=local_cron_expression,
                enabled=enabled,
            ),
        )
