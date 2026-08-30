"""Provider-neutral authenticated identities and application principals."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class PrincipalType(StrEnum):
    """The two identity classes accepted at the management boundary."""

    USER = "user"
    SERVICE = "service"


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Validated claims after the raw JWT has been discarded."""

    issuer: str
    subject: str
    permissions: frozenset[str]
    principal_type: PrincipalType
    user_id: UUID | None = None

    def with_user_id(self, user_id: UUID) -> "AuthenticatedPrincipal":
        """Attach the internal owner identity after persistence resolution."""
        return replace(self, user_id=user_id)


@dataclass(frozen=True, slots=True)
class UserIdentity:
    """Durable mapping from one external subject to an internal user UUID."""

    id: UUID
    user_id: UUID
    provider: str
    issuer: str
    subject: str
    created_at: datetime
    last_seen_at: datetime


__all__ = ["AuthenticatedPrincipal", "PrincipalType", "UserIdentity"]
