"""Preference-read endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import GetPreferencesUseCase, ProfileReader
from job_notifier.domain.jobs import SearchPreferences

router = APIRouter()


@router.get("/me/preferences", response_model=SearchPreferences)
async def handle(
    principal: ProfileReader,
    use_case: GetPreferencesUseCase,
) -> SearchPreferences:
    return await use_case.execute(principal=principal)
