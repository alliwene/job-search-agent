"""Readiness endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import ReadinessUseCase
from job_notifier.application.operations import ReadinessResult

router = APIRouter()


@router.get("/health/ready", include_in_schema=False)
async def handle(use_case: ReadinessUseCase) -> ReadinessResult:
    return await use_case.execute()
