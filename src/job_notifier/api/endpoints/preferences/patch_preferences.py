"""Preference-patch endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import PatchPreferencesUseCase, ProfileWriter
from job_notifier.api.schemas import SearchPreferencesPatch
from job_notifier.domain.jobs import SearchPreferences

router = APIRouter()


@router.patch("/me/preferences", response_model=SearchPreferences)
async def handle(
    patch: SearchPreferencesPatch,
    principal: ProfileWriter,
    use_case: PatchPreferencesUseCase,
) -> SearchPreferences:
    return await use_case.execute(
        principal=principal,
        changes=patch.changes(),
    )
