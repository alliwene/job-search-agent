"""Schedule-update endpoint."""

from uuid import UUID

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import ScheduleWriter, UpdateScheduleUseCase
from job_notifier.api.schemas import ScheduleUpdateRequest
from job_notifier.domain.schedules import JobSearchSchedule

router = APIRouter()


@router.patch("/me/schedules/{schedule_id}", response_model=JobSearchSchedule)
async def handle(
    schedule_id: UUID,
    request: ScheduleUpdateRequest,
    principal: ScheduleWriter,
    use_case: UpdateScheduleUseCase,
) -> JobSearchSchedule:
    return await use_case.execute(
        principal=principal,
        schedule_id=schedule_id,
        profile_id=request.profile_id,
        timezone=request.timezone,
        local_cron_expression=request.local_cron_expression,
        enabled=request.enabled,
    )
