"""Preference-replacement endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import ProfileWriter, PutPreferencesUseCase
from job_notifier.domain.jobs import SearchPreferences

router = APIRouter()


@router.put("/me/preferences", response_model=SearchPreferences)
async def handle(
    preferences: SearchPreferences,
    principal: ProfileWriter,
    use_case: PutPreferencesUseCase,
) -> SearchPreferences:
    return await use_case.execute(
        principal=principal,
        preferences=preferences,
    )
