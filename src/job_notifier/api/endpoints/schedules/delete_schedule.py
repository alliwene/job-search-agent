"""Schedule-deletion endpoint."""

from uuid import UUID

from fastapi import APIRouter, status

from job_notifier.api.endpoints.dependencies import DeleteScheduleUseCase, ScheduleWriter

router = APIRouter()


@router.delete("/me/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def handle(
    schedule_id: UUID,
    principal: ScheduleWriter,
    use_case: DeleteScheduleUseCase,
) -> None:
    return await use_case.execute(
        principal=principal,
        schedule_id=schedule_id,
    )
