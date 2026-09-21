"""Schedule-creation endpoint."""

from fastapi import APIRouter, status

from job_notifier.api.endpoints.dependencies import CreateScheduleUseCase, ScheduleWriter
from job_notifier.api.schemas import ScheduleCreateRequest
from job_notifier.domain.schedules import JobSearchSchedule

router = APIRouter()


@router.post(
    "/me/schedules",
    response_model=JobSearchSchedule,
    status_code=status.HTTP_201_CREATED,
)
async def handle(
    request: ScheduleCreateRequest,
    principal: ScheduleWriter,
    use_case: CreateScheduleUseCase,
) -> JobSearchSchedule:
    return await use_case.execute(
        principal=principal,
        profile_id=request.profile_id,
        timezone=request.timezone,
        local_cron_expression=request.local_cron_expression,
        enabled=request.enabled,
    )
