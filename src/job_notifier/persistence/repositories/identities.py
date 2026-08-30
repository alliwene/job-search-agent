"""External-to-internal identity mapping persistence."""

from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.auth.models import UserIdentity
from job_notifier.persistence.orm import UserIdentityRow


class UserIdentityRepository(Protocol):
    """Append-safe identity lookup and last-seen tracking."""

    async def add(self, identity: UserIdentity) -> None:
        """Stage a new durable external subject mapping."""
        ...

    async def get_external(
        self,
        *,
        provider: str,
        issuer: str,
        subject: str,
    ) -> UserIdentity | None:
        """Resolve one validated provider identity."""
        ...

    async def touch(
        self,
        identity_id: UUID,
        *,
        last_seen_at: datetime,
    ) -> UserIdentity | None:
        """Update last-seen time without changing ownership."""
        ...


class SqlAlchemyUserIdentityRepository:
    """SQLAlchemy implementation of external identity mappings."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, identity: UserIdentity) -> None:
        self._session.add(
            UserIdentityRow(
                id=identity.id,
                user_id=identity.user_id,
                provider=identity.provider,
                issuer=identity.issuer,
                subject=identity.subject,
                created_at=identity.created_at,
                last_seen_at=identity.last_seen_at,
            )
        )

    async def get_external(
        self,
        *,
        provider: str,
        issuer: str,
        subject: str,
    ) -> UserIdentity | None:
        result = await self._session.execute(
            select(UserIdentityRow).where(
                UserIdentityRow.provider == provider,
                UserIdentityRow.issuer == issuer,
                UserIdentityRow.subject == subject,
            )
        )
        row = result.scalar_one_or_none()
        return _to_domain(row) if row else None

    async def touch(
        self,
        identity_id: UUID,
        *,
        last_seen_at: datetime,
    ) -> UserIdentity | None:
        result = await self._session.execute(
            select(UserIdentityRow).where(UserIdentityRow.id == identity_id).with_for_update()
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        row.last_seen_at = last_seen_at
        await self._session.flush()
        return _to_domain(row)


def _to_domain(row: UserIdentityRow) -> UserIdentity:
    return UserIdentity(
        id=row.id,
        user_id=row.user_id,
        provider=row.provider,
        issuer=row.issuer,
        subject=row.subject,
        created_at=(
            row.created_at
            if row.created_at.tzinfo is not None
            else row.created_at.replace(tzinfo=UTC)
        ),
        last_seen_at=(
            row.last_seen_at
            if row.last_seen_at.tzinfo is not None
            else row.last_seen_at.replace(tzinfo=UTC)
        ),
    )


__all__ = ["SqlAlchemyUserIdentityRepository", "UserIdentityRepository"]
