"""Integration tests for persist-first, idempotent email coordination."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_notifier.domain.enums import (
    JobRecommendation,
    NotificationStatus,
    SearchRunStatus,
    TriggerType,
)
from job_notifier.domain.jobs import (
    JobPosting,
    SearchPreferences,
)
from job_notifier.domain.notifications import (
    Notification,
    NotificationResult,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.scoring import JobMatchScore
from job_notifier.domain.users import User
from job_notifier.notifications.exceptions import (
    NotificationDeliveryError,
    NotificationDestinationError,
)
from job_notifier.notifications.service import EmailNotificationCoordinator
from job_notifier.persistence.history import SearchHistoryService
from job_notifier.persistence.orm import Base
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork
from job_notifier.scoring.models import ScoredJob

_NOW = datetime(2026, 8, 30, 8, 0, tzinfo=UTC)
_USER_ID = UUID(int=1)
_PROFILE_ID = UUID(int=2)
_RUN_ID = UUID(int=3)


class _Provider:
    def __init__(self, results: list[NotificationResult]) -> None:
        self.results = results
        self.notifications: list[Notification] = []

    async def send(self, notification: Notification) -> NotificationResult:
        self.notifications.append(notification)
        return self.results.pop(0)


async def _database(
    *, notification_email: str | None = "alli@example.com"
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(dbapi_connection: Any, connection_record: Any) -> None:
        del connection_record
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    profile = CandidateProfile(
        profile_id=_PROFILE_ID,
        user_id=_USER_ID,
        version=1,
        current_titles=("Platform Engineer",),
    )
    run = SearchRun(
        id=_RUN_ID,
        user_id=_USER_ID,
        profile_id=_PROFILE_ID,
        profile_version=1,
        trigger_type=TriggerType.SCHEDULED,
        started_at=_NOW,
        status=SearchRunStatus.RUNNING,
        graph_version="job-search-v1",
        configuration_version="phase-11-v1",
    )
    async with SqlAlchemyUnitOfWork(session_factory) as unit_of_work:
        await unit_of_work.users.add(
            User(id=_USER_ID, is_active=True, created_at=_NOW, updated_at=_NOW)
        )
        await unit_of_work.flush()
        await unit_of_work.profiles.add(profile, content_hash="a" * 64)
        await unit_of_work.flush()
        await unit_of_work.search_preferences.put(
            user_id=_USER_ID,
            profile_id=_PROFILE_ID,
            preferences=SearchPreferences(notification_email=notification_email),
        )
        await unit_of_work.search_runs.add(run)
        await unit_of_work.commit()
    return engine, session_factory


def _selected_job() -> ScoredJob:
    return ScoredJob(
        job=JobPosting(
            id=UUID(int=10),
            source="adzuna",
            company_name="Example <script>alert(1)</script>",
            title="Senior Platform Engineer",
            location="Remote",
            description="Build reliable systems.",
            discovered_at=_NOW,
            canonical_url="https://jobs.example.com/platform",
            content_hash="b" * 64,
            canonical_key="url:https://jobs.example.com/platform",
        ),
        score=JobMatchScore(
            total_score=100,
            skills_score=30,
            experience_score=20,
            title_score=15,
            seniority_score=10,
            industry_score=10,
            location_score=5,
            compensation_score=5,
            trajectory_score=5,
            strengths=("Strong Python fit",),
            gaps=("Confirm on-call expectations",),
            recommendation=JobRecommendation.STRONG_APPLY,
            explanation="Strong fit.",
            model_name="test-model",
            prompt_version="test-prompt",
            scoring_policy_version="scoring-v1",
        ),
    )


def _coordinator(
    session_factory: async_sessionmaker[AsyncSession],
    provider: _Provider,
) -> EmailNotificationCoordinator:
    def unit_of_work_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(session_factory)

    return EmailNotificationCoordinator(
        unit_of_work_factory=unit_of_work_factory,
        history=SearchHistoryService(unit_of_work_factory=unit_of_work_factory),
        provider=provider,
    )


@pytest.mark.asyncio
async def test_email_coordinator_sends_only_one_persisted_digest_per_run() -> None:
    engine, session_factory = await _database()
    provider = _Provider(
        [NotificationResult(status=NotificationStatus.SENT, provider_message_id="message-1")]
    )
    coordinator = _coordinator(session_factory, provider)
    try:
        first = await coordinator.notify(
            user_id=_USER_ID,
            search_run_id=_RUN_ID,
            selected_jobs=(_selected_job(),),
        )
        repeated = await coordinator.notify(
            user_id=_USER_ID,
            search_run_id=_RUN_ID,
            selected_jobs=(_selected_job(),),
        )
    finally:
        await engine.dispose()

    assert first.sent_count == 1
    assert repeated.already_sent is True
    assert repeated.notification_ids == first.notification_ids
    assert len(provider.notifications) == 1
    assert provider.notifications[0].status is NotificationStatus.SENDING
    assert "<script>" not in provider.notifications[0].body
    assert "&lt;script&gt;" in provider.notifications[0].body


@pytest.mark.asyncio
async def test_email_coordinator_persists_failure_and_retries_the_same_intent() -> None:
    engine, session_factory = await _database()
    provider = _Provider(
        [
            NotificationResult(
                status=NotificationStatus.FAILED,
                error_code="resend_timeout",
                error_message="email provider request timed out",
            ),
            NotificationResult(status=NotificationStatus.SENT, provider_message_id="message-2"),
        ]
    )
    coordinator = _coordinator(session_factory, provider)
    try:
        with pytest.raises(NotificationDeliveryError, match="resend_timeout"):
            await coordinator.notify(
                user_id=_USER_ID,
                search_run_id=_RUN_ID,
                selected_jobs=(_selected_job(),),
            )
        delivered = await coordinator.notify(
            user_id=_USER_ID,
            search_run_id=_RUN_ID,
            selected_jobs=(_selected_job(),),
        )
    finally:
        await engine.dispose()

    assert delivered.sent_count == 1
    assert len(provider.notifications) == 2
    assert provider.notifications[0].id == provider.notifications[1].id
    assert provider.notifications[0].idempotency_key == provider.notifications[1].idempotency_key


@pytest.mark.asyncio
async def test_email_coordinator_requires_a_per_user_destination() -> None:
    engine, session_factory = await _database(notification_email=None)
    provider = _Provider([])
    coordinator = _coordinator(session_factory, provider)
    try:
        with pytest.raises(NotificationDestinationError, match="notification_email"):
            await coordinator.notify(
                user_id=_USER_ID,
                search_run_id=_RUN_ID,
                selected_jobs=(_selected_job(),),
            )
    finally:
        await engine.dispose()

    assert provider.notifications == []
