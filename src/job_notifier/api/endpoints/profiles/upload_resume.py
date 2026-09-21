"""Resume-ingestion endpoint."""

from typing import Annotated

from fastapi import APIRouter, File, UploadFile

from job_notifier.api.endpoints.dependencies import ProfileWriter, UploadResumeUseCase
from job_notifier.api.schemas import ProfileUpdateResponse

router = APIRouter()


@router.post("/me/resume", response_model=ProfileUpdateResponse)
async def handle(
    principal: ProfileWriter,
    use_case: UploadResumeUseCase,
    file: Annotated[UploadFile, File(...)],
) -> object:
    return await use_case.execute(principal=principal, file=file)
