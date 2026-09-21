"""Run-detail endpoint."""

from uuid import UUID

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import GetRunUseCase, RunReader
from job_notifier.api.schemas import SearchRunResponse

router = APIRouter()


@router.get("/me/runs/{run_id}", response_model=SearchRunResponse)
async def handle(run_id: UUID, principal: RunReader, use_case: GetRunUseCase) -> object:
    return await use_case.execute(principal=principal, run_id=run_id)
