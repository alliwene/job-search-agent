"""User repository contract and SQLAlchemy implementation."""

from datetime import UTC
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.domain.models import User
from job_notifier.persistence.orm import UserRow


class UserRepository(Protocol):
    """Persistence operations for top-level ownership records."""

    async def add(self, user: User) -> None:
        """Stage a new user for persistence."""
        ...

    async def get(self, user_id: UUID) -> User | None:
        """Return a user by its ownership identifier."""
        ...

    async def set_active(self, user_id: UUID, *, is_active: bool) -> User | None:
        """Update the user's enabled state without deleting history."""
        ...


class SqlAlchemyUserRepository:
    """SQLAlchemy-backed user repository bound to one unit-of-work session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, user: User) -> None:
        self._session.add(
            UserRow(
                id=user.id,
                is_active=user.is_active,
                created_at=user.created_at,
                updated_at=user.updated_at,
            )
        )

    async def get(self, user_id: UUID) -> User | None:
        result = await self._session.execute(select(UserRow).where(UserRow.id == user_id))
        row = result.scalar_one_or_none()
        return self._to_domain(row) if row else None

    async def set_active(self, user_id: UUID, *, is_active: bool) -> User | None:
        result = await self._session.execute(
            select(UserRow).where(UserRow.id == user_id).with_for_update()
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        row.is_active = is_active
        await self._session.flush()
        await self._session.refresh(row)
        return self._to_domain(row)

    @staticmethod
    def _to_domain(row: UserRow) -> User:
        return User(
            id=row.id,
            is_active=row.is_active,
            created_at=(
                row.created_at
                if row.created_at.tzinfo is not None
                else row.created_at.replace(tzinfo=UTC)
            ),
            updated_at=(
                row.updated_at
                if row.updated_at.tzinfo is not None
                else row.updated_at.replace(tzinfo=UTC)
            ),
        )
