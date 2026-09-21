"""Persisted notification intents and delivery outcomes."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from pydantic import Field, model_validator

from job_notifier.domain.base import DomainModel
from job_notifier.domain.enums import NotificationStatus


class Notification(DomainModel):
    id: UUID
    user_id: UUID
    search_run_id: UUID
    channel: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1, max_length=512)
    status: NotificationStatus = NotificationStatus.PENDING
    provider_message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def validate_delivery_metadata(self) -> "Notification":
        _validate_delivery(
            self.status,
            self.provider_message_id,
            self.error_code,
            self.error_message,
        )
        return self


class NotificationResult(DomainModel):
    status: NotificationStatus
    provider_message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @model_validator(mode="after")
    def validate_status(self) -> "NotificationResult":
        _validate_delivery(
            self.status,
            self.provider_message_id,
            self.error_code,
            self.error_message,
        )
        return self


class NotificationRepository(Protocol):
    async def add(self, notification: Notification) -> None: ...

    async def get(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
    ) -> Notification | None: ...

    async def get_by_idempotency_key(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
    ) -> Notification | None: ...

    async def update_delivery(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
        result: NotificationResult,
    ) -> Notification | None: ...

    async def claim_for_delivery(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
    ) -> Notification | None: ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[Notification]: ...


def _validate_delivery(
    status: NotificationStatus,
    provider_message_id: str | None,
    error_code: str | None,
    error_message: str | None,
) -> None:
    if status is NotificationStatus.SENT and not provider_message_id:
        raise ValueError("provider_message_id is required for a sent notification")
    if status is NotificationStatus.FAILED and not error_code:
        raise ValueError("error_code is required for a failed notification")
    if status is not NotificationStatus.SENT and provider_message_id:
        raise ValueError("provider_message_id is only valid for a sent notification")
    if status is not NotificationStatus.FAILED and (error_code or error_message):
        raise ValueError("error metadata is only valid for a failed notification")
