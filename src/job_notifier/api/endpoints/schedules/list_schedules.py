"""Schedule-list endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import ListSchedulesUseCase, ScheduleReader
from job_notifier.domain.schedules import JobSearchSchedule

router = APIRouter()


@router.get("/me/schedules", response_model=list[JobSearchSchedule])
async def handle(
    principal: ScheduleReader,
    use_case: ListSchedulesUseCase,
) -> list[JobSearchSchedule]:
    return await use_case.execute(principal=principal)
