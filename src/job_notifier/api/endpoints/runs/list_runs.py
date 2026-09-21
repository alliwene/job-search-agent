"""Run-list endpoint."""

from typing import Annotated

from fastapi import APIRouter, Query

from job_notifier.api.endpoints.dependencies import ListRunsUseCase, RunReader
from job_notifier.api.schemas import SearchRunResponse

router = APIRouter()


@router.get("/me/runs", response_model=list[SearchRunResponse])
async def handle(
    principal: RunReader,
    use_case: ListRunsUseCase,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> object:
    return await use_case.execute(principal=principal, limit=limit)
