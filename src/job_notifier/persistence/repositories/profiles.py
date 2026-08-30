"""Ownership-scoped profile and preference repositories."""

from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.domain.models import CandidateProfile, SearchPreferences
from job_notifier.persistence.orm import (
    CandidateProfileRow,
    CandidateProfileVersionRow,
    SearchPreferencesRow,
)


class CandidateProfileRepository(Protocol):
    """Append-only profile version storage."""

    async def add(self, profile: CandidateProfile, *, content_hash: str) -> None:
        """Stage an immutable candidate profile version."""
        ...

    async def get_latest_for_user(self, *, user_id: UUID) -> CandidateProfile | None:
        """Return the newest profile version belonging to a user."""
        ...

    async def get_latest(self, *, user_id: UUID, profile_id: UUID) -> CandidateProfile | None:
        """Return the newest version of a specific user-owned profile."""
        ...

    async def get_version(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        version: int,
    ) -> CandidateProfile | None:
        """Return an exact historical version belonging to a user."""
        ...


class SearchPreferencesRepository(Protocol):
    """Current explicit search preferences for a user/profile."""

    async def get(self, *, user_id: UUID, profile_id: UUID) -> SearchPreferences | None:
        """Return preferences without crossing the user ownership boundary."""
        ...

    async def put(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        preferences: SearchPreferences,
    ) -> None:
        """Create or replace explicit preferences for a user/profile."""
        ...


class SqlAlchemyCandidateProfileRepository:
    """SQLAlchemy implementation of append-only profile versions."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, profile: CandidateProfile, *, content_hash: str) -> None:
        aggregate = await self._session.get(CandidateProfileRow, profile.profile_id)
        if aggregate is None:
            self._session.add(CandidateProfileRow(id=profile.profile_id, user_id=profile.user_id))
        elif aggregate.user_id != profile.user_id:
            raise ValueError("profile aggregate belongs to another user")

        self._session.add(
            CandidateProfileVersionRow(
                profile_id=profile.profile_id,
                version=profile.version,
                user_id=profile.user_id,
                content_hash=content_hash,
                profile_data=profile.model_dump(mode="json"),
            )
        )

    async def get_latest_for_user(self, *, user_id: UUID) -> CandidateProfile | None:
        statement = (
            select(CandidateProfileVersionRow)
            .where(CandidateProfileVersionRow.user_id == user_id)
            .order_by(CandidateProfileVersionRow.version.desc())
            .limit(1)
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        return self._to_domain(row) if row else None

    async def get_latest(self, *, user_id: UUID, profile_id: UUID) -> CandidateProfile | None:
        statement = (
            select(CandidateProfileVersionRow)
            .where(
                CandidateProfileVersionRow.user_id == user_id,
                CandidateProfileVersionRow.profile_id == profile_id,
            )
            .order_by(CandidateProfileVersionRow.version.desc())
            .limit(1)
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        return self._to_domain(row) if row else None

    async def get_version(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        version: int,
    ) -> CandidateProfile | None:
        statement = select(CandidateProfileVersionRow).where(
            CandidateProfileVersionRow.user_id == user_id,
            CandidateProfileVersionRow.profile_id == profile_id,
            CandidateProfileVersionRow.version == version,
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        return self._to_domain(row) if row else None

    @staticmethod
    def _to_domain(row: CandidateProfileVersionRow) -> CandidateProfile:
        return CandidateProfile.model_validate(row.profile_data)


class SqlAlchemySearchPreferencesRepository:
    """SQLAlchemy implementation of current search preferences."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, *, user_id: UUID, profile_id: UUID) -> SearchPreferences | None:
        statement = select(SearchPreferencesRow).where(
            SearchPreferencesRow.user_id == user_id,
            SearchPreferencesRow.profile_id == profile_id,
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        if row is None:
            return None
        data = {**row.preferences_data, "notification_email": row.notification_email}
        return SearchPreferences.model_validate(data)

    async def put(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        preferences: SearchPreferences,
    ) -> None:
        statement = select(SearchPreferencesRow).where(
            SearchPreferencesRow.user_id == user_id,
            SearchPreferencesRow.profile_id == profile_id,
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        data = preferences.model_dump(mode="json", exclude={"notification_email"})
        if row is None:
            self._session.add(
                SearchPreferencesRow(
                    user_id=user_id,
                    profile_id=profile_id,
                    notification_email=preferences.notification_email,
                    preferences_data=data,
                )
            )
            return
        row.notification_email = preferences.notification_email
        row.preferences_data = data
