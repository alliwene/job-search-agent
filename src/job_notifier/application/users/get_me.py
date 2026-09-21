"""Get the authenticated internal user."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.principal import user_id
from job_notifier.application.unit_of_work import UserUnitOfWorkFactory
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.exceptions import EntityNotFoundError


@dataclass(frozen=True, slots=True)
class CurrentUser:
    user_id: UUID
    is_active: bool
    permissions: tuple[str, ...]


@dataclass(slots=True)
class GetMe:
    unit_of_work_factory: UserUnitOfWorkFactory

    async def execute(self, *, principal: AuthenticatedPrincipal) -> CurrentUser:
        async with self.unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.get(user_id(principal))
        if user is None:
            raise EntityNotFoundError("user does not exist")
        return CurrentUser(
            user_id=user.id,
            is_active=user.is_active,
            permissions=tuple(sorted(principal.permissions)),
        )
