"""Ownership-scoped notification repository contract."""

from typing import Protocol
from uuid import UUID

from job_notifier.domain.models import Notification


class NotificationRepository(Protocol):
    """Notification intent/history used to enforce idempotency."""

    async def add(self, notification: Notification) -> None:
        """Persist intent before any provider call."""
        ...

    async def get(self, *, user_id: UUID, notification_id: UUID) -> Notification | None:
        """Return a notification only when it belongs to the supplied user."""
        ...

    async def get_by_idempotency_key(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
    ) -> Notification | None:
        """Return an existing intent for a stable user-scoped key."""
        ...
