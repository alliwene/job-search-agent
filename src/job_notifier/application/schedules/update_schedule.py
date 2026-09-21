"""Update a job-search schedule."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.principal import user_id
from job_notifier.application.schedules.ports import ScheduleManagement
from job_notifier.domain.schedules import JobSearchSchedule
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.scheduling.models import ScheduleUpdate


@dataclass(slots=True)
class UpdateSchedule:
    schedules: ScheduleManagement

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        schedule_id: UUID,
        profile_id: UUID | None,
        timezone: str | None,
        local_cron_expression: str | None,
        enabled: bool | None,
    ) -> JobSearchSchedule:
        return await self.schedules.update(
            user_id=user_id(principal),
            schedule_id=schedule_id,
            values=ScheduleUpdate(
                profile_id=profile_id,
                timezone=timezone,
                local_cron_expression=local_cron_expression,
                enabled=enabled,
            ),
        )
