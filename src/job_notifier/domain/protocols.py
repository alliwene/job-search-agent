"""Infrastructure protocols consumed by application services in later phases."""

from collections.abc import Sequence
from typing import Protocol

from job_notifier.domain.models import (
    JobSearchRequest,
    Notification,
    NotificationResult,
    RawJob,
)


class JobSearchProvider(Protocol):
    """Provider-neutral asynchronous job search boundary."""

    @property
    def name(self) -> str:
        """Return a stable provider identifier."""
        ...

    async def search(self, request: JobSearchRequest) -> Sequence[RawJob]:
        """Search for jobs without leaking provider types to callers."""
        ...


class NotificationProvider(Protocol):
    """Channel-neutral, idempotency-aware notification boundary."""

    async def send(self, notification: Notification) -> NotificationResult:
        """Send a previously persisted notification intent."""
        ...
