"""Ownership-scoped canonical job repository contract."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from job_notifier.domain.models import JobPosting


class JobRepository(Protocol):
    """Canonical job access viewed through a user's observations."""

    async def get(self, *, user_id: UUID, job_id: UUID) -> JobPosting | None:
        """Return a job only when it has been observed for the supplied user."""
        ...

    async def list_discovered_since(
        self,
        *,
        user_id: UUID,
        discovered_since: datetime,
        limit: int,
    ) -> Sequence[JobPosting]:
        """List recently observed jobs for exactly one user."""
        ...
