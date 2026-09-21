"""Transactional application service for durable search and notification history."""

from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from job_notifier.domain.history import SearchHistory
from job_notifier.domain.notifications import (
    Notification,
    NotificationResult,
)
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.unit_of_work import HistoryUnitOfWork
from job_notifier.exceptions import EntityNotFoundError
from job_notifier.persistence.database import Database
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork

UnitOfWorkFactory = Callable[[], HistoryUnitOfWork]


def create_search_history_service(database: Database) -> "SearchHistoryService":
    """Compose a search-history service from the process-level database owner."""
    return SearchHistoryService(
        unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(database.session_factory)
    )


class SearchHistoryService:
    """Persist one complete run history atomically and update delivery state safely."""

    def __init__(self, *, unit_of_work_factory: UnitOfWorkFactory) -> None:
        self._unit_of_work_factory = unit_of_work_factory

    async def persist(self, history: SearchHistory) -> None:
        """Commit the run and all append-only child history in one transaction."""
        async with self._unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.get(history.run.user_id)
            if user is None:
                raise EntityNotFoundError("search history user does not exist")
            profile = await unit_of_work.profiles.get_version(
                user_id=history.run.user_id,
                profile_id=history.run.profile_id,
                version=history.run.profile_version,
            )
            if profile is None:
                raise EntityNotFoundError("search history profile version does not exist")

            await unit_of_work.search_runs.add(history.run)
            await unit_of_work.flush()
            for query in history.queries:
                await unit_of_work.search_queries.add(query)
            await unit_of_work.flush()
            for provider_run in history.provider_runs:
                await unit_of_work.provider_runs.add(provider_run)
            await unit_of_work.flush()
            for job in history.canonical_jobs:
                await unit_of_work.jobs.put(job)
            await unit_of_work.flush()
            for observation in history.observations:
                await unit_of_work.job_observations.add(observation)
            await unit_of_work.flush()
            for filter_result in history.filter_results:
                await unit_of_work.filter_results.add(filter_result)
            for evaluation in history.evaluations:
                await unit_of_work.evaluations.add(evaluation)
            for notification in history.notifications:
                existing = await unit_of_work.notifications.get_by_idempotency_key(
                    user_id=notification.user_id,
                    idempotency_key=notification.idempotency_key,
                )
                if existing is None:
                    await unit_of_work.notifications.add(notification)
            await unit_of_work.commit()

    async def update_run(self, run: SearchRun) -> SearchRun:
        """Update mutable run summary fields without changing its ownership."""
        async with self._unit_of_work_factory() as unit_of_work:
            updated = await unit_of_work.search_runs.update(run)
            if updated is None:
                raise EntityNotFoundError("search run does not exist")
            await unit_of_work.commit()
            return updated

    async def create_notification(self, notification: Notification) -> Notification:
        """Return the existing intent for the key or commit a new pending intent."""
        try:
            async with self._unit_of_work_factory() as unit_of_work:
                existing = await unit_of_work.notifications.get_by_idempotency_key(
                    user_id=notification.user_id,
                    idempotency_key=notification.idempotency_key,
                )
                if existing is not None:
                    return existing
                run = await unit_of_work.search_runs.get(
                    user_id=notification.user_id,
                    run_id=notification.search_run_id,
                )
                if run is None:
                    raise EntityNotFoundError("notification search run does not exist")
                await unit_of_work.notifications.add(notification)
                await unit_of_work.commit()
                return notification
        except IntegrityError:
            # A concurrent worker can win the same idempotency key between the read and commit.
            async with self._unit_of_work_factory() as unit_of_work:
                existing = await unit_of_work.notifications.get_by_idempotency_key(
                    user_id=notification.user_id,
                    idempotency_key=notification.idempotency_key,
                )
            if existing is None:
                raise
            return existing

    async def update_notification(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
        result: NotificationResult,
    ) -> Notification:
        """Commit a provider delivery result for one user-owned notification."""
        async with self._unit_of_work_factory() as unit_of_work:
            notification = await unit_of_work.notifications.update_delivery(
                user_id=user_id,
                notification_id=notification_id,
                result=result,
            )
            if notification is None:
                raise EntityNotFoundError("notification does not exist")
            await unit_of_work.commit()
            return notification

    async def claim_notification(
        self,
        *,
        user_id: UUID,
        notification_id: UUID,
    ) -> Notification | None:
        """Atomically claim a pending or failed notification for one provider call."""
        async with self._unit_of_work_factory() as unit_of_work:
            notification = await unit_of_work.notifications.claim_for_delivery(
                user_id=user_id,
                notification_id=notification_id,
            )
            if notification is not None:
                await unit_of_work.commit()
            return notification
