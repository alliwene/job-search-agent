"""Persist-first coordination for one email digest per search run."""

from collections.abc import Callable, Sequence
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from job_notifier.domain.enums import NotificationStatus
from job_notifier.domain.notifications import (
    Notification,
    NotificationResult,
)
from job_notifier.domain.unit_of_work import NotificationUnitOfWork
from job_notifier.exceptions import EntityNotFoundError
from job_notifier.graph.context import NotificationDispatch
from job_notifier.notifications.exceptions import (
    NotificationDeliveryError,
    NotificationDestinationError,
)
from job_notifier.notifications.templates import render_job_digest
from job_notifier.persistence.history import SearchHistoryService
from job_notifier.scoring.models import ScoredJob

UnitOfWorkFactory = Callable[[], NotificationUnitOfWork]


class NotificationProvider(Protocol):
    """Deliver a persisted notification intent through one channel."""

    async def send(self, notification: Notification) -> NotificationResult: ...


class EmailNotificationCoordinator:
    """Build, persist, claim, and deliver one selected-job digest per run."""

    def __init__(
        self,
        *,
        unit_of_work_factory: UnitOfWorkFactory,
        history: SearchHistoryService,
        provider: NotificationProvider,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._history = history
        self._provider = provider

    async def notify(
        self,
        *,
        user_id: UUID,
        search_run_id: UUID,
        selected_jobs: Sequence[ScoredJob],
    ) -> NotificationDispatch:
        """Deliver a ranked digest while making the database the idempotency authority."""
        if not selected_jobs:
            return NotificationDispatch()
        destination = await self._destination_for_run(
            user_id=user_id,
            search_run_id=search_run_id,
        )
        subject, body = render_job_digest(tuple(selected_jobs))
        idempotency_key = f"email-digest-v1:{user_id}:{search_run_id}"
        intent = Notification(
            id=uuid5(NAMESPACE_URL, idempotency_key),
            user_id=user_id,
            search_run_id=search_run_id,
            channel="email",
            destination=destination,
            subject=subject,
            body=body,
            idempotency_key=idempotency_key,
        )
        persisted = await self._history.create_notification(intent)
        if persisted.status in {NotificationStatus.SENT, NotificationStatus.SENDING}:
            return NotificationDispatch(
                notification_ids=(persisted.id,),
                already_sent=True,
            )

        claimed = await self._history.claim_notification(
            user_id=user_id,
            notification_id=persisted.id,
        )
        if claimed is None:
            return NotificationDispatch(
                notification_ids=(persisted.id,),
                already_sent=True,
            )

        try:
            result = await self._provider.send(claimed)
        except Exception:
            result = NotificationResult(
                status=NotificationStatus.FAILED,
                error_code="notification_provider_error",
                error_message="email provider failed unexpectedly",
            )
        if result.status not in {NotificationStatus.SENT, NotificationStatus.FAILED}:
            result = NotificationResult(
                status=NotificationStatus.FAILED,
                error_code="notification_provider_result_invalid",
                error_message="email provider returned a non-terminal result",
            )
        delivered = await self._history.update_notification(
            user_id=user_id,
            notification_id=claimed.id,
            result=result,
        )
        if delivered.status is NotificationStatus.FAILED:
            raise NotificationDeliveryError(
                f"email delivery failed with {delivered.error_code or 'unknown_error'}"
            )
        return NotificationDispatch(notification_ids=(delivered.id,), sent_count=1)

    async def _destination_for_run(self, *, user_id: UUID, search_run_id: UUID) -> str:
        async with self._unit_of_work_factory() as unit_of_work:
            run = await unit_of_work.search_runs.get(user_id=user_id, run_id=search_run_id)
            if run is None:
                raise EntityNotFoundError("notification search run does not exist")
            preferences = await unit_of_work.search_preferences.get(
                user_id=user_id,
                profile_id=run.profile_id,
            )
        if preferences is None or preferences.notification_email is None:
            raise NotificationDestinationError(
                "notification_email is required in search preferences"
            )
        return preferences.notification_email
