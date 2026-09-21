"""Administrative user provisioning use case."""

from dataclasses import dataclass
from typing import Protocol

from job_notifier.domain.users import User


class IdentityProvisioner(Protocol):
    async def provision(
        self,
        *,
        issuer: str,
        subject: str,
        is_active: bool = True,
    ) -> User: ...


@dataclass(slots=True)
class CreateUser:
    identities: IdentityProvisioner
    issuer: str

    async def execute(self, *, principal: object, subject: str, is_active: bool) -> User:
        del principal
        return await self.identities.provision(
            issuer=self.issuer,
            subject=subject,
            is_active=is_active,
        )
