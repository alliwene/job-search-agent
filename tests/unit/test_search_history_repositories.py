"""Persistence tests for complete Phase 5 business history."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_notifier.domain.enums import (
    DuplicateReason,
    JobRecommendation,
    NotificationStatus,
    ProviderSearchStatus,
    RemoteEligibilityScope,
    SearchRunStatus,
    TriggerType,
    VisaSponsorship,
    WorkArrangement,
)
from job_notifier.domain.history import (
    JobEvaluation,
    JobFilterRecord,
    JobObservation,
    SearchHistory,
    SearchProviderRun,
    SearchQueryRecord,
)
from job_notifier.domain.jobs import (
    JobPosting,
    SearchQuery,
)
from job_notifier.domain.notifications import (
    Notification,
    NotificationResult,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.scoring import FilterResult, JobMatchScore
from job_notifier.persistence.history import SearchHistoryService
from job_notifier.persistence.orm import (
    Base,
    CandidateProfileRow,
    CandidateProfileVersionRow,
    UserRow,
)
from job_notifier.persistence.repositories.jobs import (
    SqlAlchemyJobEvaluationRepository,
    SqlAlchemyJobFilterResultRepository,
    SqlAlchemyJobObservationRepository,
    SqlAlchemyJobRepository,
)
from job_notifier.persistence.repositories.notifications import (
    SqlAlchemyNotificationRepository,
)
from job_notifier.persistence.repositories.runs import (
    SqlAlchemySearchProviderRunRepository,
    SqlAlchemySearchQueryRepository,
    SqlAlchemySearchRunRepository,
)
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork

_NOW = datetime(2026, 8, 29, 9, 0, tzinfo=UTC)
_USER_ID = UUID(int=1)
_OTHER_USER_ID = UUID(int=2)
_PROFILE_ID = UUID(int=10)


async def _database() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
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
    await _seed_owners(session_factory)
    return engine, session_factory


async def _seed_owners(session_factory: async_sessionmaker[AsyncSession]) -> None:
    profile = CandidateProfile(
        profile_id=_PROFILE_ID,
        user_id=_USER_ID,
        version=1,
        current_titles=("Platform Engineer",),
        skills=("Python",),
    )
    async with session_factory() as session:
        session.add_all(
            (
                UserRow(
                    id=_USER_ID,
                    is_active=True,
                    created_at=_NOW,
                    updated_at=_NOW,
                ),
                UserRow(
                    id=_OTHER_USER_ID,
                    is_active=True,
                    created_at=_NOW,
                    updated_at=_NOW,
                ),
            )
        )
        await session.flush()
        session.add(CandidateProfileRow(id=_PROFILE_ID, user_id=_USER_ID, created_at=_NOW))
        await session.flush()
        session.add(
            CandidateProfileVersionRow(
                profile_id=_PROFILE_ID,
                version=1,
                user_id=_USER_ID,
                content_hash="f" * 64,
                profile_data=profile.model_dump(mode="json"),
                created_at=_NOW,
            )
        )
        await session.commit()


def _job(*, description: str, content_hash: str, discovered_at: datetime) -> JobPosting:
    return JobPosting(
        id=UUID(int=100),
        external_id="provider-100",
        external_id_is_stable=True,
        source="example",
        company_name="Example Corp",
        title="Senior Platform Engineer",
        country="GB",
        location="Remote",
        remote_type=WorkArrangement.REMOTE,
        remote_eligibility_scope=RemoteEligibilityScope.RESTRICTED,
        remote_eligible_countries=("NG", "GH"),
        visa_sponsorship=VisaSponsorship.AVAILABLE,
        description=description,
        posted_at=discovered_at - timedelta(days=1),
        discovered_at=discovered_at,
        canonical_url="https://jobs.example.test/100",
        content_hash=content_hash,
        canonical_key="canonical-job-100",
    )


def _score(*, total: int, policy_version: str) -> JobMatchScore:
    skills = min(total, 30)
    experience = min(total - skills, 20)
    title = min(total - skills - experience, 15)
    seniority = min(total - skills - experience - title, 10)
    industry = min(total - skills - experience - title - seniority, 10)
    used = skills + experience + title + seniority + industry
    location = min(total - used, 5)
    compensation = min(total - used - location, 5)
    trajectory = total - used - location - compensation
    return JobMatchScore(
        total_score=total,
        skills_score=skills,
        experience_score=experience,
        title_score=title,
        seniority_score=seniority,
        industry_score=industry,
        location_score=location,
        compensation_score=compensation,
        trajectory_score=trajectory,
        strengths=("Direct platform experience",),
        gaps=("Compensation is unknown",),
        recommendation=(JobRecommendation.STRONG_APPLY if total >= 90 else JobRecommendation.APPLY),
        explanation="Evidence-backed fit.",
        model_name="score-model",
        prompt_version="score_job_v1",
        scoring_policy_version=policy_version,
    )


def _history(
    *,
    sequence: int,
    job: JobPosting,
    score: JobMatchScore,
    include_notification: bool = False,
) -> SearchHistory:
    run_id = UUID(int=1_000 + sequence)
    query_id = UUID(int=2_000 + sequence)
    provider_run_id = UUID(int=3_000 + sequence)
    completed_at = _NOW + timedelta(hours=sequence)
    run = SearchRun(
        id=run_id,
        user_id=_USER_ID,
        profile_id=_PROFILE_ID,
        profile_version=1,
        trigger_type=TriggerType.SCHEDULED,
        started_at=completed_at - timedelta(minutes=2),
        completed_at=completed_at,
        status=SearchRunStatus.SUCCESS,
        queries_generated=1,
        jobs_received=1,
        jobs_normalized=1,
        jobs_filtered_out=0,
        jobs_scored=1,
        jobs_selected=1,
        graph_version="graph-v1",
        configuration_version="phase-5-v1",
    )
    query = SearchQueryRecord(
        user_id=_USER_ID,
        search_run_id=run_id,
        query=SearchQuery(
            query_id=query_id,
            terms="Senior Platform Engineer Python",
            target_title="Senior Platform Engineer",
            location="Remote",
            remote_only=True,
            rationale="Matches explicit preferences.",
        ),
        created_at=run.started_at,
    )
    provider_run = SearchProviderRun(
        id=provider_run_id,
        user_id=_USER_ID,
        search_run_id=run_id,
        search_query_id=query_id,
        provider="example",
        status=ProviderSearchStatus.SUCCESS,
        jobs_received=1,
        duration_ms=250,
        started_at=run.started_at,
        completed_at=run.started_at + timedelta(milliseconds=250),
    )
    observation = JobObservation(
        id=UUID(int=4_000 + sequence),
        user_id=_USER_ID,
        search_run_id=run_id,
        search_query_id=query_id,
        provider_run_id=provider_run_id,
        job_id=job.id,
        observed_job=job,
        observed_at=job.discovered_at,
    )
    filter_record = JobFilterRecord(
        id=UUID(int=5_000 + sequence),
        user_id=_USER_ID,
        search_run_id=run_id,
        job_id=job.id,
        result=FilterResult(accepted=True),
        filtered_at=job.discovered_at,
    )
    evaluation = JobEvaluation(
        id=UUID(int=6_000 + sequence),
        user_id=_USER_ID,
        search_run_id=run_id,
        profile_id=_PROFILE_ID,
        profile_version=1,
        job_id=job.id,
        score=score,
        rank=1,
        selected=True,
        evaluated_at=job.discovered_at,
    )
    notifications = (
        (
            Notification(
                id=UUID(int=7_000 + sequence),
                user_id=_USER_ID,
                search_run_id=run_id,
                channel="email",
                destination="user@example.test",
                subject="New job matches",
                body="One strong match.",
                idempotency_key=f"{_USER_ID}:{run_id}:email",
            ),
        )
        if include_notification
        else ()
    )
    return SearchHistory(
        run=run,
        queries=(query,),
        provider_runs=(provider_run,),
        canonical_jobs=(job,),
        observations=(observation,),
        filter_results=(filter_record,),
        evaluations=(evaluation,),
        notifications=notifications,
    )


def test_search_history_rejects_cross_owner_children() -> None:
    history = _history(
        sequence=1,
        job=_job(
            description="Build Python platform services.",
            content_hash="a" * 64,
            discovered_at=_NOW,
        ),
        score=_score(total=90, policy_version="scoring-v1"),
    )
    values = history.model_dump()
    values["queries"][0]["user_id"] = _OTHER_USER_ID

    with pytest.raises(ValidationError, match="search run owner"):
        SearchHistory.model_validate(values)


@pytest.mark.asyncio
async def test_complete_history_round_trips_with_owner_scoped_reads() -> None:
    engine, session_factory = await _database()
    try:
        job = _job(
            description="Build Python platform services.",
            content_hash="a" * 64,
            discovered_at=_NOW,
        )
        history = _history(
            sequence=1,
            job=job,
            score=_score(total=90, policy_version="scoring-v1"),
            include_notification=True,
        )
        service = SearchHistoryService(
            unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(session_factory)
        )

        await service.persist(history)

        async with session_factory() as session:
            runs = SqlAlchemySearchRunRepository(session)
            queries = SqlAlchemySearchQueryRepository(session)
            provider_runs = SqlAlchemySearchProviderRunRepository(session)
            jobs = SqlAlchemyJobRepository(session)
            observations = SqlAlchemyJobObservationRepository(session)
            filters = SqlAlchemyJobFilterResultRepository(session)
            evaluations = SqlAlchemyJobEvaluationRepository(session)
            notifications = SqlAlchemyNotificationRepository(session)

            assert await runs.get(user_id=_USER_ID, run_id=history.run.id) == history.run
            assert await runs.get(user_id=_OTHER_USER_ID, run_id=history.run.id) is None
            assert (
                await queries.list_for_run(user_id=_USER_ID, run_id=history.run.id)
                == history.queries
            )
            assert (
                await provider_runs.list_for_run(user_id=_USER_ID, run_id=history.run.id)
                == history.provider_runs
            )
            assert await jobs.get(user_id=_USER_ID, job_id=job.id) == job
            assert await jobs.get(user_id=_OTHER_USER_ID, job_id=job.id) is None
            assert (
                await observations.list_for_run(user_id=_USER_ID, run_id=history.run.id)
                == history.observations
            )
            assert (
                await filters.list_for_run(user_id=_USER_ID, run_id=history.run.id)
                == history.filter_results
            )
            assert (
                await evaluations.list_for_run(user_id=_USER_ID, run_id=history.run.id)
                == history.evaluations
            )
            assert (
                await evaluations.list_selected_for_run(
                    user_id=_USER_ID,
                    run_id=history.run.id,
                )
                == history.evaluations
            )
            assert (
                await notifications.list_for_run(user_id=_USER_ID, run_id=history.run.id)
                == history.notifications
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_canonical_refresh_preserves_observations_and_evaluation_history() -> None:
    engine, session_factory = await _database()
    try:
        first_job = _job(
            description="Original Python platform description.",
            content_hash="a" * 64,
            discovered_at=_NOW,
        )
        second_job = _job(
            description="Updated Python platform description with Kubernetes.",
            content_hash="b" * 64,
            discovered_at=_NOW + timedelta(days=7),
        )
        service = SearchHistoryService(
            unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(session_factory)
        )

        await service.persist(
            _history(
                sequence=1,
                job=first_job,
                score=_score(total=82, policy_version="scoring-v1"),
            )
        )
        await service.persist(
            _history(
                sequence=2,
                job=second_job,
                score=_score(total=92, policy_version="scoring-v2"),
            )
        )

        async with session_factory() as session:
            jobs = SqlAlchemyJobRepository(session)
            observations = SqlAlchemyJobObservationRepository(session)
            evaluations = SqlAlchemyJobEvaluationRepository(session)

            latest = await jobs.get(user_id=_USER_ID, job_id=first_job.id)
            assert latest is not None
            assert latest.description == second_job.description
            historical_observations = await observations.list_for_job(
                user_id=_USER_ID,
                job_id=first_job.id,
                limit=10,
            )
            assert tuple(item.observed_job.description for item in historical_observations) == (
                second_job.description,
                first_job.description,
            )
            historical_evaluations = await evaluations.list_for_job(
                user_id=_USER_ID,
                job_id=first_job.id,
                limit=10,
            )
            assert tuple(item.score.total_score for item in historical_evaluations) == (92, 82)
            assert tuple(item.score.scoring_policy_version for item in historical_evaluations) == (
                "scoring-v2",
                "scoring-v1",
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_notification_intent_is_reused_and_delivery_state_is_updated() -> None:
    engine, session_factory = await _database()
    try:
        history = _history(
            sequence=1,
            job=_job(
                description="Build Python platform services.",
                content_hash="a" * 64,
                discovered_at=_NOW,
            ),
            score=_score(total=90, policy_version="scoring-v1"),
            include_notification=True,
        )
        service = SearchHistoryService(
            unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(session_factory)
        )
        await service.persist(history)
        original = history.notifications[0]
        duplicate = original.model_copy(update={"id": UUID(int=99_999)})

        assert await service.create_notification(duplicate) == original

        sent = await service.update_notification(
            user_id=_USER_ID,
            notification_id=original.id,
            result=NotificationResult(
                status=NotificationStatus.SENT,
                provider_message_id="provider-message-1",
            ),
        )
        assert sent.status is NotificationStatus.SENT
        assert sent.provider_message_id == "provider-message-1"

        completed_run = history.run.model_copy(update={"notifications_sent": 1})
        assert await service.update_run(completed_run) == completed_run

        with pytest.raises(ValueError, match="immutable"):
            await service.update_run(
                completed_run.model_copy(update={"configuration_version": "changed"})
            )
        with pytest.raises(ValueError, match="cannot move"):
            await service.update_notification(
                user_id=_USER_ID,
                notification_id=original.id,
                result=NotificationResult(status=NotificationStatus.PENDING),
            )

        async with session_factory() as session:
            notifications = SqlAlchemyNotificationRepository(session)
            records = await notifications.list_for_run(
                user_id=_USER_ID,
                run_id=history.run.id,
            )
            assert records == (sent,)
            assert (
                await notifications.get(
                    user_id=_OTHER_USER_ID,
                    notification_id=original.id,
                )
                is None
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_invalid_historical_reference_rolls_back_the_whole_history() -> None:
    engine, session_factory = await _database()
    try:
        observed_job = _job(
            description="Build Python platform services.",
            content_hash="a" * 64,
            discovered_at=_NOW,
        )
        base = _history(
            sequence=1,
            job=observed_job,
            score=_score(total=90, policy_version="scoring-v1"),
        )
        missing_job_id = UUID(int=555_555)
        invalid_observation = base.observations[0].model_copy(
            update={
                "job_id": missing_job_id,
                "duplicate_reason": DuplicateReason.CONTENT_SIGNATURE,
                "matched_historical": True,
            }
        )
        invalid_filter = base.filter_results[0].model_copy(update={"job_id": missing_job_id})
        invalid_evaluation = base.evaluations[0].model_copy(update={"job_id": missing_job_id})
        invalid_history = base.model_copy(
            update={
                "canonical_jobs": (),
                "observations": (invalid_observation,),
                "filter_results": (invalid_filter,),
                "evaluations": (invalid_evaluation,),
            }
        )
        service = SearchHistoryService(
            unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(session_factory)
        )

        with pytest.raises(IntegrityError):
            await service.persist(invalid_history)

        async with session_factory() as session:
            runs = SqlAlchemySearchRunRepository(session)
            assert await runs.get(user_id=_USER_ID, run_id=base.run.id) is None
    finally:
        await engine.dispose()
