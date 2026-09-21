"""Job-detail endpoint."""

from uuid import UUID

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import GetJobUseCase, JobReader
from job_notifier.domain.jobs import JobPosting

router = APIRouter()


@router.get("/me/jobs/{job_id}", response_model=JobPosting)
async def handle(job_id: UUID, principal: JobReader, use_case: GetJobUseCase) -> JobPosting:
    return await use_case.execute(principal=principal, job_id=job_id)
