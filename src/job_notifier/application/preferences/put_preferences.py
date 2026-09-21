"""Replace explicit search preferences."""

from dataclasses import dataclass

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import ProfileUnitOfWorkFactory
from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.exceptions import EntityNotFoundError


@dataclass(slots=True)
class PutPreferences:
    unit_of_work_factory: ProfileUnitOfWorkFactory

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        preferences: SearchPreferences,
    ) -> SearchPreferences:
        owner_id = user_id(principal)
        async with self.unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=owner_id)
            if profile is None:
                raise EntityNotFoundError("profile does not exist")
            await unit_of_work.search_preferences.put(
                user_id=owner_id,
                profile_id=profile.profile_id,
                preferences=preferences,
            )
            await unit_of_work.commit()
        return preferences
