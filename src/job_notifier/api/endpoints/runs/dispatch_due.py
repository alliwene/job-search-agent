"""Due-schedule dispatch endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import DispatchDueUseCase, Dispatcher
from job_notifier.api.schemas import DispatchResponse

router = APIRouter()


@router.post("/internal/dispatch", response_model=DispatchResponse)
async def handle(principal: Dispatcher, use_case: DispatchDueUseCase) -> object:
    return await use_case.execute(principal=principal)
