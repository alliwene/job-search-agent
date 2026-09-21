"""Administrative user activation use case."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.unit_of_work import UserUnitOfWorkFactory
from job_notifier.domain.users import User
from job_notifier.exceptions import EntityNotFoundError


@dataclass(slots=True)
class UpdateUser:
    unit_of_work_factory: UserUnitOfWorkFactory

    async def execute(
        self,
        *,
        principal: object,
        user_id: UUID,
        is_active: bool,
    ) -> User:
        del principal
        async with self.unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.set_active(user_id, is_active=is_active)
            if user is None:
                raise EntityNotFoundError("user does not exist")
            await unit_of_work.commit()
        return user
