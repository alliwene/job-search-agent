"""Get effective search preferences."""

from dataclasses import dataclass

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import ProfileUnitOfWorkFactory
from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.exceptions import EntityNotFoundError


@dataclass(slots=True)
class GetPreferences:
    unit_of_work_factory: ProfileUnitOfWorkFactory

    async def execute(self, *, principal: AuthenticatedPrincipal) -> SearchPreferences:
        async with self.unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=user_id(principal))
            if profile is None:
                raise EntityNotFoundError("profile does not exist")
            preferences = await unit_of_work.search_preferences.get(
                user_id=user_id(principal),
                profile_id=profile.profile_id,
            )
        return preferences or SearchPreferences()
