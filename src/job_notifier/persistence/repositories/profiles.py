"""Ownership-scoped personalization repository contracts."""

from typing import Protocol
from uuid import UUID

from job_notifier.domain.models import CandidateProfile, SearchPreferences


class CandidateProfileRepository(Protocol):
    """Append-only profile version storage."""

    async def add(self, profile: CandidateProfile) -> None:
        """Stage an immutable candidate profile version."""
        ...

    async def get_latest(self, *, user_id: UUID, profile_id: UUID) -> CandidateProfile | None:
        """Return the newest version belonging to a user."""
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
