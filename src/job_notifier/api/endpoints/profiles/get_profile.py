"""Profile-read endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import GetProfileUseCase, ProfileReader
from job_notifier.domain.profiles import CandidateProfile

router = APIRouter()


@router.get("/me/profile", response_model=CandidateProfile)
async def handle(principal: ProfileReader, use_case: GetProfileUseCase) -> CandidateProfile:
    return await use_case.execute(principal=principal)
