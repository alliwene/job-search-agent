"""Ownership-scoped repositories for runs, queries, and provider outcomes."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from job_notifier.domain.enums import SearchRunStatus
from job_notifier.domain.history import SearchProviderRun, SearchQueryRecord
from job_notifier.domain.models import SearchQuery, SearchRun
from job_notifier.persistence.orm import SearchProviderRunRow, SearchQueryRow, SearchRunRow


class SearchRunRepository(Protocol):
    """Search-run business history."""

    async def add(self, run: SearchRun) -> None:
        """Stage a new run summary."""
        ...

    async def update(self, run: SearchRun) -> SearchRun | None:
        """Replace the mutable summary only when the run belongs to the same user."""
        ...

    async def get(self, *, user_id: UUID, run_id: UUID) -> SearchRun | None:
        """Return a run only when it belongs to the supplied user."""
        ...

    async def list_recent(self, *, user_id: UUID, limit: int) -> Sequence[SearchRun]:
        """List one user's recent runs newest-first."""
        ...


class SearchQueryRepository(Protocol):
    """Append-only generated-query history."""

    async def add(self, record: SearchQueryRecord) -> None:
        """Stage one query under its owning run."""
        ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[SearchQueryRecord]:
        """Return the queries generated for one user-owned run."""
        ...


class SearchProviderRunRepository(Protocol):
    """Append-only provider invocation history."""

    async def add(self, provider_run: SearchProviderRun) -> None:
        """Stage one provider outcome."""
        ...

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[SearchProviderRun]:
        """Return provider outcomes for one user-owned run."""
        ...


class SqlAlchemySearchRunRepository:
    """SQLAlchemy implementation of ownership-scoped run summaries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, run: SearchRun) -> None:
        self._session.add(_run_row(run))

    async def update(self, run: SearchRun) -> SearchRun | None:
        result = await self._session.execute(
            select(SearchRunRow)
            .where(SearchRunRow.id == run.id, SearchRunRow.user_id == run.user_id)
            .with_for_update()
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        immutable_values = (
            (row.schedule_id, run.schedule_id),
            (row.profile_id, run.profile_id),
            (row.profile_version, run.profile_version),
            (row.trigger_type, run.trigger_type.value),
            (_aware(row.started_at), run.started_at),
            (row.graph_version, run.graph_version),
            (row.configuration_version, run.configuration_version),
        )
        if any(stored != proposed for stored, proposed in immutable_values):
            raise ValueError("immutable search-run context cannot be changed")
        current_status = SearchRunStatus(row.status)
        allowed_statuses = {
            SearchRunStatus.PENDING: {
                SearchRunStatus.PENDING,
                SearchRunStatus.RUNNING,
                SearchRunStatus.FAILED,
            },
            SearchRunStatus.RUNNING: {
                SearchRunStatus.RUNNING,
                SearchRunStatus.SUCCESS,
                SearchRunStatus.PARTIAL_SUCCESS,
                SearchRunStatus.FAILED,
            },
            SearchRunStatus.SUCCESS: {SearchRunStatus.SUCCESS},
            SearchRunStatus.PARTIAL_SUCCESS: {SearchRunStatus.PARTIAL_SUCCESS},
            SearchRunStatus.FAILED: {SearchRunStatus.FAILED},
        }
        if run.status not in allowed_statuses[current_status]:
            raise ValueError(f"search run cannot move from {current_status} to {run.status}")
        count_fields = (
            "queries_generated",
            "jobs_received",
            "jobs_normalized",
            "jobs_duplicate",
            "jobs_filtered_out",
            "jobs_scored",
            "jobs_selected",
            "notifications_sent",
        )
        if any(getattr(run, field) < getattr(row, field) for field in count_fields):
            raise ValueError("search-run counters cannot decrease")
        values = _mutable_run_values(run)
        for field_name, value in values.items():
            setattr(row, field_name, value)
        await self._session.flush()
        return _run_domain(row)

    async def get(self, *, user_id: UUID, run_id: UUID) -> SearchRun | None:
        result = await self._session.execute(
            select(SearchRunRow).where(
                SearchRunRow.id == run_id,
                SearchRunRow.user_id == user_id,
            )
        )
        row = result.scalar_one_or_none()
        return _run_domain(row) if row else None

    async def list_recent(self, *, user_id: UUID, limit: int) -> Sequence[SearchRun]:
        if limit < 1:
            raise ValueError("limit must be positive")
        result = await self._session.execute(
            select(SearchRunRow)
            .where(SearchRunRow.user_id == user_id)
            .order_by(SearchRunRow.started_at.desc(), SearchRunRow.id)
            .limit(limit)
        )
        return tuple(_run_domain(row) for row in result.scalars())


class SqlAlchemySearchQueryRepository:
    """SQLAlchemy implementation of generated-query history."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, record: SearchQueryRecord) -> None:
        query = record.query
        self._session.add(
            SearchQueryRow(
                id=query.query_id,
                user_id=record.user_id,
                search_run_id=record.search_run_id,
                terms=query.terms,
                target_title=query.target_title,
                location=query.location,
                remote_only=query.remote_only,
                rationale=query.rationale,
                created_at=record.created_at,
            )
        )

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[SearchQueryRecord]:
        result = await self._session.execute(
            select(SearchQueryRow)
            .where(
                SearchQueryRow.user_id == user_id,
                SearchQueryRow.search_run_id == run_id,
            )
            .order_by(SearchQueryRow.created_at, SearchQueryRow.id)
        )
        return tuple(_query_domain(row) for row in result.scalars())


class SqlAlchemySearchProviderRunRepository:
    """SQLAlchemy implementation of provider invocation history."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, provider_run: SearchProviderRun) -> None:
        self._session.add(
            SearchProviderRunRow(
                id=provider_run.id,
                user_id=provider_run.user_id,
                search_run_id=provider_run.search_run_id,
                search_query_id=provider_run.search_query_id,
                provider=provider_run.provider,
                status=provider_run.status.value,
                jobs_received=provider_run.jobs_received,
                duration_ms=provider_run.duration_ms,
                started_at=provider_run.started_at,
                completed_at=provider_run.completed_at,
                error_code=provider_run.error_code,
            )
        )

    async def list_for_run(
        self,
        *,
        user_id: UUID,
        run_id: UUID,
    ) -> Sequence[SearchProviderRun]:
        result = await self._session.execute(
            select(SearchProviderRunRow)
            .where(
                SearchProviderRunRow.user_id == user_id,
                SearchProviderRunRow.search_run_id == run_id,
            )
            .order_by(SearchProviderRunRow.started_at, SearchProviderRunRow.id)
        )
        return tuple(_provider_run_domain(row) for row in result.scalars())


def _run_values(run: SearchRun) -> dict[str, object]:
    return {
        "schedule_id": run.schedule_id,
        "profile_id": run.profile_id,
        "profile_version": run.profile_version,
        "trigger_type": run.trigger_type.value,
        "started_at": run.started_at,
        "graph_version": run.graph_version,
        "configuration_version": run.configuration_version,
        **_mutable_run_values(run),
    }


def _mutable_run_values(run: SearchRun) -> dict[str, object]:
    return {
        "completed_at": run.completed_at,
        "status": run.status.value,
        "queries_generated": run.queries_generated,
        "jobs_received": run.jobs_received,
        "jobs_normalized": run.jobs_normalized,
        "jobs_duplicate": run.jobs_duplicate,
        "jobs_filtered_out": run.jobs_filtered_out,
        "jobs_scored": run.jobs_scored,
        "jobs_selected": run.jobs_selected,
        "notifications_sent": run.notifications_sent,
        "langsmith_trace_id": run.langsmith_trace_id,
        "error_code": run.error_code,
        "error_message": run.error_message,
    }


def _run_row(run: SearchRun) -> SearchRunRow:
    return SearchRunRow(id=run.id, user_id=run.user_id, **_run_values(run))


def _run_domain(row: SearchRunRow) -> SearchRun:
    return SearchRun(
        id=row.id,
        user_id=row.user_id,
        schedule_id=row.schedule_id,
        profile_id=row.profile_id,
        profile_version=row.profile_version,
        trigger_type=row.trigger_type,
        started_at=_aware(row.started_at),
        completed_at=_aware(row.completed_at) if row.completed_at else None,
        status=row.status,
        queries_generated=row.queries_generated,
        jobs_received=row.jobs_received,
        jobs_normalized=row.jobs_normalized,
        jobs_duplicate=row.jobs_duplicate,
        jobs_filtered_out=row.jobs_filtered_out,
        jobs_scored=row.jobs_scored,
        jobs_selected=row.jobs_selected,
        notifications_sent=row.notifications_sent,
        graph_version=row.graph_version,
        configuration_version=row.configuration_version,
        langsmith_trace_id=row.langsmith_trace_id,
        error_code=row.error_code,
        error_message=row.error_message,
    )


def _query_domain(row: SearchQueryRow) -> SearchQueryRecord:
    return SearchQueryRecord(
        user_id=row.user_id,
        search_run_id=row.search_run_id,
        query=SearchQuery(
            query_id=row.id,
            terms=row.terms,
            target_title=row.target_title,
            location=row.location,
            remote_only=row.remote_only,
            rationale=row.rationale,
        ),
        created_at=_aware(row.created_at),
    )


def _provider_run_domain(row: SearchProviderRunRow) -> SearchProviderRun:
    return SearchProviderRun(
        id=row.id,
        user_id=row.user_id,
        search_run_id=row.search_run_id,
        search_query_id=row.search_query_id,
        provider=row.provider,
        status=row.status,
        jobs_received=row.jobs_received,
        duration_ms=row.duration_ms,
        started_at=_aware(row.started_at),
        completed_at=_aware(row.completed_at),
        error_code=row.error_code,
    )


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
