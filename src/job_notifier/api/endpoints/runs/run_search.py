"""Manual-search endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import RunCreator, RunSearchUseCase
from job_notifier.api.schemas import ManualRunRequest, ManualRunResponse

router = APIRouter()


@router.post("/me/search", response_model=ManualRunResponse)
async def handle(
    principal: RunCreator,
    use_case: RunSearchUseCase,
    request: ManualRunRequest | None = None,
) -> object:
    return await use_case.execute(
        principal=principal,
        request=request,
    )
