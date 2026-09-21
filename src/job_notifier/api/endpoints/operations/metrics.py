"""Metrics endpoint."""

from typing import Annotated

from fastapi import APIRouter, Header
from fastapi.responses import PlainTextResponse

from job_notifier.api.endpoints.dependencies import MetricsUseCase

router = APIRouter()


@router.get("/metrics", include_in_schema=False, response_class=PlainTextResponse)
async def handle(
    use_case: MetricsUseCase,
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    return await use_case.execute(authorization=authorization)
