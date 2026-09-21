"""Liveness endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import LivenessUseCase

router = APIRouter()


@router.get("/health/live", include_in_schema=False)
async def handle(use_case: LivenessUseCase) -> dict[str, str]:
    return await use_case.execute()
