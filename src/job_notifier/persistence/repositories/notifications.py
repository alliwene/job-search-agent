"""Ownership-scoped idempotent notification persistence."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.domain.enums import NotificationStatus
from job_notifier.domain.models import Notification, NotificationResult
from job_notifier.persistence.orm import NotificationRow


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

    async def update_delivery(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
        result: NotificationResult,
    ) -> Notification | None:
        """Advance delivery state without creating another intent."""
        ...

    async def claim_for_delivery(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
    ) -> Notification | None:
        """Atomically move one pending or failed intent to sending."""
        ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[Notification]:
        """Return notification intents for one user-owned run."""
        ...


class SqlAlchemyNotificationRepository:
    """SQLAlchemy implementation with a database-backed idempotency key."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, notification: Notification) -> None:
        self._session.add(
            NotificationRow(
                id=notification.id,
                user_id=notification.user_id,
                search_run_id=notification.search_run_id,
                channel=notification.channel,
                destination=notification.destination,
                subject=notification.subject,
                body=notification.body,
                idempotency_key=notification.idempotency_key,
                status=notification.status.value,
                provider_message_id=notification.provider_message_id,
                error_code=notification.error_code,
                error_message=notification.error_message,
            )
        )

    async def get(self, *, user_id: UUID, notification_id: UUID) -> Notification | None:
        result = await self._session.execute(
            select(NotificationRow).where(
                NotificationRow.id == notification_id,
                NotificationRow.user_id == user_id,
            )
        )
        row = result.scalar_one_or_none()
        return _to_domain(row) if row else None

    async def get_by_idempotency_key(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
    ) -> Notification | None:
        result = await self._session.execute(
            select(NotificationRow).where(
                NotificationRow.user_id == user_id,
                NotificationRow.idempotency_key == idempotency_key,
            )
        )
        row = result.scalar_one_or_none()
        return _to_domain(row) if row else None

    async def update_delivery(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
        result: NotificationResult,
    ) -> Notification | None:
        query = await self._session.execute(
            select(NotificationRow)
            .where(
                NotificationRow.id == notification_id,
                NotificationRow.user_id == user_id,
            )
            .with_for_update()
        )
        row = query.scalar_one_or_none()
        if row is None:
            return None
        current_status = NotificationStatus(row.status)
        allowed_transitions = {
            NotificationStatus.PENDING: {
                NotificationStatus.SENDING,
                NotificationStatus.SENT,
                NotificationStatus.FAILED,
            },
            NotificationStatus.SENDING: {
                NotificationStatus.SENT,
                NotificationStatus.FAILED,
            },
            NotificationStatus.FAILED: {
                NotificationStatus.SENDING,
                NotificationStatus.SENT,
                NotificationStatus.FAILED,
            },
            NotificationStatus.SENT: {NotificationStatus.SENT},
        }
        if result.status not in allowed_transitions[current_status]:
            raise ValueError(
                f"notification status cannot move from {current_status} to {result.status}"
            )
        if current_status is NotificationStatus.SENT and (
            result.provider_message_id != row.provider_message_id
        ):
            raise ValueError("a sent notification cannot change provider_message_id")
        row.status = result.status.value
        row.provider_message_id = result.provider_message_id
        row.error_code = result.error_code
        row.error_message = result.error_message
        await self._session.flush()
        return _to_domain(row)

    async def claim_for_delivery(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
    ) -> Notification | None:
        statement = (
            update(NotificationRow)
            .where(
                NotificationRow.id == notification_id,
                NotificationRow.user_id == user_id,
                NotificationRow.status.in_(
                    (NotificationStatus.PENDING.value, NotificationStatus.FAILED.value)
                ),
            )
            .values(
                status=NotificationStatus.SENDING.value,
                provider_message_id=None,
                error_code=None,
                error_message=None,
            )
            .returning(NotificationRow)
        )
        result = await self._session.execute(statement)
        row = result.scalar_one_or_none()
        return _to_domain(row) if row else None

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[Notification]:
        result = await self._session.execute(
            select(NotificationRow)
            .where(
                NotificationRow.user_id == user_id,
                NotificationRow.search_run_id == run_id,
            )
            .order_by(NotificationRow.created_at, NotificationRow.id)
        )
        return tuple(_to_domain(row) for row in result.scalars())


def _to_domain(row: NotificationRow) -> Notification:
    return Notification(
        id=row.id,
        user_id=row.user_id,
        search_run_id=row.search_run_id,
        channel=row.channel,
        destination=row.destination,
        subject=row.subject,
        body=row.body,
        idempotency_key=row.idempotency_key,
        status=row.status,
        provider_message_id=row.provider_message_id,
        error_code=row.error_code,
        error_message=row.error_message,
    )
