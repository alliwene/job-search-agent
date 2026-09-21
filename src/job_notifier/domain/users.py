"""User ownership and external identity domain values."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import field_validator, model_validator

from job_notifier.domain.base import DomainModel, require_aware


class User(DomainModel):
    """Minimal multi-user ownership record."""

    id: UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def validate_timestamps(cls, value: datetime, info: object) -> datetime:
        field_name = getattr(info, "field_name", "timestamp")
        validated = require_aware(value, field_name)
        assert validated is not None
        return validated

    @model_validator(mode="after")
    def validate_updated_at(self) -> "User":
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be earlier than created_at")
        return self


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


class UserRepository(Protocol):
    async def add(self, user: User) -> None: ...

    async def get(self, user_id: UUID) -> User | None: ...

    async def set_active(self, user_id: UUID, *, is_active: bool) -> User | None: ...


class UserIdentityRepository(Protocol):
    async def add(self, identity: UserIdentity) -> None: ...

    async def get_external(
        self,
        *,
        provider: str,
        issuer: str,
        subject: str,
    ) -> UserIdentity | None: ...

    async def touch(
        self,
        identity_id: UUID,
        *,
        last_seen_at: datetime,
    ) -> UserIdentity | None: ...
