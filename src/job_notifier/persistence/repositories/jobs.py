"""Canonical job, observation, filtering, and evaluation repositories."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.domain.history import JobEvaluation, JobFilterRecord, JobObservation
from job_notifier.domain.models import JobPosting
from job_notifier.domain.scoring import FilterResult, JobMatchScore
from job_notifier.persistence.orm import (
    JobEvaluationRow,
    JobFilterResultRow,
    JobObservationRow,
    JobRow,
)


class JobRepository(Protocol):
    """Canonical jobs viewed through a user's immutable observations."""

    async def put(self, job: JobPosting) -> None:
        """Insert a canonical job or refresh its latest representation."""
        ...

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


class JobObservationRepository(Protocol):
    """Append-only provider discovery evidence."""

    async def add(self, observation: JobObservation) -> None:
        """Stage one immutable job observation."""
        ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobObservation]:
        """Return observations for one user-owned run."""
        ...

    async def list_for_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
        limit: int,
    ) -> Sequence[JobObservation]:
        """Return one user's discovery history for a canonical job."""
        ...


class JobFilterResultRepository(Protocol):
    """Append-only deterministic filter decisions."""

    async def add(self, record: JobFilterRecord) -> None:
        """Stage one filter result."""
        ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobFilterRecord]:
        """Return filter outcomes for one user-owned run."""
        ...


class JobEvaluationRepository(Protocol):
    """Append-only semantic evaluation history."""

    async def add(self, evaluation: JobEvaluation) -> None:
        """Stage one immutable evaluation."""
        ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobEvaluation]:
        """Return evaluations for one user-owned run."""
        ...

    async def list_for_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
        limit: int,
    ) -> Sequence[JobEvaluation]:
        """Return a user's historical evaluations of one canonical job."""
        ...

    async def list_selected_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobEvaluation]:
        """Return selected evaluations in deterministic rank order."""
        ...


class SqlAlchemyJobRepository:
    """SQLAlchemy implementation of canonical jobs with user-scoped reads."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def put(self, job: JobPosting) -> None:
        result = await self._session.execute(
            select(JobRow).where(
                (JobRow.id == job.id) | (JobRow.canonical_key == job.canonical_key)
            )
        )
        matching_rows = tuple(result.scalars())
        if len(matching_rows) > 1:
            raise ValueError("job identity conflicts with two canonical records")
        row = matching_rows[0] if matching_rows else None
        if row is None:
            self._session.add(_job_row(job))
            return
        if row.id != job.id:
            raise ValueError("canonical job key is already assigned to another job")
        first_discovered_at = min(_aware(row.first_discovered_at), job.discovered_at)
        last_discovered_at = max(_aware(row.last_discovered_at), job.discovered_at)
        values = _job_values(job)
        for field_name, value in values.items():
            setattr(row, field_name, value)
        row.first_discovered_at = first_discovered_at
        row.last_discovered_at = last_discovered_at

    async def get(self, *, user_id: UUID, job_id: UUID) -> JobPosting | None:
        result = await self._session.execute(
            select(JobRow)
            .join(JobObservationRow, JobObservationRow.job_id == JobRow.id)
            .where(JobRow.id == job_id, JobObservationRow.user_id == user_id)
            .limit(1)
        )
        row = result.scalar_one_or_none()
        return _job_domain(row) if row else None

    async def list_discovered_since(
        self,
        *,
        user_id: UUID,
        discovered_since: datetime,
        limit: int,
    ) -> Sequence[JobPosting]:
        if limit < 1:
            raise ValueError("limit must be positive")
        result = await self._session.execute(
            select(JobRow)
            .join(JobObservationRow, JobObservationRow.job_id == JobRow.id)
            .where(
                JobObservationRow.user_id == user_id,
                JobObservationRow.observed_at >= discovered_since,
            )
            .distinct()
            .order_by(JobRow.last_discovered_at.desc(), JobRow.id)
            .limit(limit)
        )
        return tuple(_job_domain(row) for row in result.scalars())


class SqlAlchemyJobObservationRepository:
    """SQLAlchemy implementation of immutable job observations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, observation: JobObservation) -> None:
        observed_job = observation.observed_job
        self._session.add(
            JobObservationRow(
                id=observation.id,
                user_id=observation.user_id,
                search_run_id=observation.search_run_id,
                search_query_id=observation.search_query_id,
                provider_run_id=observation.provider_run_id,
                job_id=observation.job_id,
                observed_job_id=observed_job.id,
                provider=observed_job.source,
                external_id=observed_job.external_id,
                observed_url=observed_job.canonical_url,
                content_hash=observed_job.content_hash,
                observed_job_data=observed_job.model_dump(mode="json"),
                observed_at=observation.observed_at,
                duplicate_reason=(
                    observation.duplicate_reason.value if observation.duplicate_reason else None
                ),
                matched_historical=observation.matched_historical,
            )
        )

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobObservation]:
        result = await self._session.execute(
            select(JobObservationRow)
            .where(
                JobObservationRow.user_id == user_id,
                JobObservationRow.search_run_id == run_id,
            )
            .order_by(JobObservationRow.observed_at, JobObservationRow.id)
        )
        return tuple(_observation_domain(row) for row in result.scalars())

    async def list_for_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
        limit: int,
    ) -> Sequence[JobObservation]:
        if limit < 1:
            raise ValueError("limit must be positive")
        result = await self._session.execute(
            select(JobObservationRow)
            .where(
                JobObservationRow.user_id == user_id,
                JobObservationRow.job_id == job_id,
            )
            .order_by(JobObservationRow.observed_at.desc(), JobObservationRow.id)
            .limit(limit)
        )
        return tuple(_observation_domain(row) for row in result.scalars())


class SqlAlchemyJobFilterResultRepository:
    """SQLAlchemy implementation of deterministic filter history."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, record: JobFilterRecord) -> None:
        self._session.add(
            JobFilterResultRow(
                id=record.id,
                user_id=record.user_id,
                search_run_id=record.search_run_id,
                job_id=record.job_id,
                accepted=record.result.accepted,
                reasons=list(record.result.reasons),
                filtered_at=record.filtered_at,
            )
        )

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobFilterRecord]:
        result = await self._session.execute(
            select(JobFilterResultRow)
            .where(
                JobFilterResultRow.user_id == user_id,
                JobFilterResultRow.search_run_id == run_id,
            )
            .order_by(JobFilterResultRow.filtered_at, JobFilterResultRow.id)
        )
        return tuple(_filter_domain(row) for row in result.scalars())


class SqlAlchemyJobEvaluationRepository:
    """SQLAlchemy implementation of append-only semantic evaluations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, evaluation: JobEvaluation) -> None:
        score = evaluation.score
        self._session.add(
            JobEvaluationRow(
                id=evaluation.id,
                user_id=evaluation.user_id,
                search_run_id=evaluation.search_run_id,
                profile_id=evaluation.profile_id,
                profile_version=evaluation.profile_version,
                job_id=evaluation.job_id,
                rank_position=evaluation.rank,
                selected=evaluation.selected,
                total_score=score.total_score,
                skills_score=score.skills_score,
                experience_score=score.experience_score,
                title_score=score.title_score,
                seniority_score=score.seniority_score,
                industry_score=score.industry_score,
                location_score=score.location_score,
                compensation_score=score.compensation_score,
                trajectory_score=score.trajectory_score,
                strengths=list(score.strengths),
                gaps=list(score.gaps),
                missing_required_skills=list(score.missing_required_skills),
                recommendation=score.recommendation.value,
                explanation=score.explanation,
                model_name=score.model_name,
                prompt_version=score.prompt_version,
                scoring_policy_version=score.scoring_policy_version,
                evaluated_at=evaluation.evaluated_at,
            )
        )

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobEvaluation]:
        result = await self._session.execute(
            select(JobEvaluationRow)
            .where(
                JobEvaluationRow.user_id == user_id,
                JobEvaluationRow.search_run_id == run_id,
            )
            .order_by(JobEvaluationRow.evaluated_at, JobEvaluationRow.id)
        )
        return tuple(_evaluation_domain(row) for row in result.scalars())

    async def list_for_job(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
        limit: int,
    ) -> Sequence[JobEvaluation]:
        if limit < 1:
            raise ValueError("limit must be positive")
        result = await self._session.execute(
            select(JobEvaluationRow)
            .where(
                JobEvaluationRow.user_id == user_id,
                JobEvaluationRow.job_id == job_id,
            )
            .order_by(JobEvaluationRow.evaluated_at.desc(), JobEvaluationRow.id)
            .limit(limit)
        )
        return tuple(_evaluation_domain(row) for row in result.scalars())

    async def list_selected_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[JobEvaluation]:
        result = await self._session.execute(
            select(JobEvaluationRow)
            .where(
                JobEvaluationRow.user_id == user_id,
                JobEvaluationRow.search_run_id == run_id,
                JobEvaluationRow.selected.is_(True),
            )
            .order_by(JobEvaluationRow.rank_position)
        )
        return tuple(_evaluation_domain(row) for row in result.scalars())


def _job_values(job: JobPosting) -> dict[str, object]:
    return {
        "external_id": job.external_id,
        "external_id_is_stable": job.external_id_is_stable,
        "source": job.source,
        "company_name": job.company_name,
        "title": job.title,
        "country": job.country,
        "location": job.location,
        "remote_type": job.remote_type.value if job.remote_type else None,
        "eligibility_data": {
            "remote_eligibility_scope": job.remote_eligibility_scope.value,
            "remote_eligible_countries": list(job.remote_eligible_countries),
            "visa_sponsorship": job.visa_sponsorship.value,
        },
        "description": job.description,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "salary_currency": job.salary_currency,
        "posted_at": job.posted_at,
        "canonical_url": job.canonical_url,
        "employment_type": job.employment_type.value if job.employment_type else None,
        "content_hash": job.content_hash,
        "canonical_key": job.canonical_key,
    }


def _job_row(job: JobPosting) -> JobRow:
    return JobRow(
        id=job.id,
        first_discovered_at=job.discovered_at,
        last_discovered_at=job.discovered_at,
        **_job_values(job),
    )


def _job_domain(row: JobRow) -> JobPosting:
    eligibility = row.eligibility_data or {}
    remote_scope = eligibility.get("remote_eligibility_scope")
    if not isinstance(remote_scope, str):
        remote_scope = "unknown"
    raw_countries = eligibility.get("remote_eligible_countries")
    remote_countries = (
        tuple(value for value in raw_countries if isinstance(value, str))
        if isinstance(raw_countries, (list, tuple))
        else ()
    )
    visa_sponsorship = eligibility.get("visa_sponsorship")
    if not isinstance(visa_sponsorship, str):
        visa_sponsorship = "unknown"
    return JobPosting(
        id=row.id,
        external_id=row.external_id,
        external_id_is_stable=row.external_id_is_stable,
        source=row.source,
        company_name=row.company_name,
        title=row.title,
        country=row.country,
        location=row.location,
        remote_type=row.remote_type,
        remote_eligibility_scope=remote_scope,
        remote_eligible_countries=remote_countries,
        visa_sponsorship=visa_sponsorship,
        description=row.description,
        salary_min=row.salary_min,
        salary_max=row.salary_max,
        salary_currency=row.salary_currency,
        posted_at=_aware(row.posted_at) if row.posted_at else None,
        discovered_at=_aware(row.last_discovered_at),
        canonical_url=row.canonical_url,
        employment_type=row.employment_type,
        content_hash=row.content_hash,
        canonical_key=row.canonical_key,
    )


def _observation_domain(row: JobObservationRow) -> JobObservation:
    return JobObservation(
        id=row.id,
        user_id=row.user_id,
        search_run_id=row.search_run_id,
        search_query_id=row.search_query_id,
        provider_run_id=row.provider_run_id,
        job_id=row.job_id,
        observed_job=JobPosting.model_validate(row.observed_job_data),
        observed_at=_aware(row.observed_at),
        duplicate_reason=row.duplicate_reason,
        matched_historical=row.matched_historical,
    )


def _filter_domain(row: JobFilterResultRow) -> JobFilterRecord:
    return JobFilterRecord(
        id=row.id,
        user_id=row.user_id,
        search_run_id=row.search_run_id,
        job_id=row.job_id,
        result=FilterResult(accepted=row.accepted, reasons=tuple(row.reasons)),
        filtered_at=_aware(row.filtered_at),
    )


def _evaluation_domain(row: JobEvaluationRow) -> JobEvaluation:
    return JobEvaluation(
        id=row.id,
        user_id=row.user_id,
        search_run_id=row.search_run_id,
        profile_id=row.profile_id,
        profile_version=row.profile_version,
        job_id=row.job_id,
        rank=row.rank_position,
        selected=row.selected,
        score=JobMatchScore(
            total_score=row.total_score,
            skills_score=row.skills_score,
            experience_score=row.experience_score,
            title_score=row.title_score,
            seniority_score=row.seniority_score,
            industry_score=row.industry_score,
            location_score=row.location_score,
            compensation_score=row.compensation_score,
            trajectory_score=row.trajectory_score,
            strengths=tuple(row.strengths),
            gaps=tuple(row.gaps),
            missing_required_skills=tuple(row.missing_required_skills),
            recommendation=row.recommendation,
            explanation=row.explanation,
            model_name=row.model_name,
            prompt_version=row.prompt_version,
            scoring_policy_version=row.scoring_policy_version,
        ),
        evaluated_at=_aware(row.evaluated_at),
    )


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
