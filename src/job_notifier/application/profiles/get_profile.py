"""Get the authenticated user's latest profile."""

from dataclasses import dataclass

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import ProfileUnitOfWorkFactory
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.exceptions import EntityNotFoundError


@dataclass(slots=True)
class GetProfile:
    unit_of_work_factory: ProfileUnitOfWorkFactory

    async def execute(self, *, principal: AuthenticatedPrincipal) -> CandidateProfile:
        async with self.unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.profiles.get_latest_for_user(user_id=user_id(principal))
        if profile is None:
            raise EntityNotFoundError("profile does not exist")
        return profile
