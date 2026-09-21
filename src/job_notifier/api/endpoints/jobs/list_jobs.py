"""Job-list endpoint."""

from typing import Annotated

from fastapi import APIRouter, Query

from job_notifier.api.endpoints.dependencies import JobReader, ListJobsUseCase
from job_notifier.domain.jobs import JobPosting

router = APIRouter()


@router.get("/me/jobs", response_model=list[JobPosting])
async def handle(
    principal: JobReader,
    use_case: ListJobsUseCase,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[JobPosting]:
    return await use_case.execute(
        principal=principal,
        days=days,
        limit=limit,
    )
