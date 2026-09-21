"""Current-user endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import CurrentUser, GetMeUseCase
from job_notifier.api.schemas import MeResponse

router = APIRouter()


@router.get("/me", response_model=MeResponse)
async def handle(principal: CurrentUser, use_case: GetMeUseCase) -> object:
    return await use_case.execute(principal=principal)
