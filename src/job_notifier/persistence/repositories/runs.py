"""Ownership-scoped search-run repository contract."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from job_notifier.domain.models import SearchRun


class SearchRunRepository(Protocol):
    """Search-run business history."""

    async def add(self, run: SearchRun) -> None:
        """Stage a new run summary."""
        ...

    async def get(self, *, user_id: UUID, run_id: UUID) -> SearchRun | None:
        """Return a run only when it belongs to the supplied user."""
        ...

    async def list_recent(self, *, user_id: UUID, limit: int) -> Sequence[SearchRun]:
        """List one user's recent runs newest-first."""
        ...
