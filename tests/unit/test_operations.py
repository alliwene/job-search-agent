"""Production readiness and aggregate monitoring tests."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from job_notifier.constants import DATABASE_SCHEMA_REVISION
from job_notifier.observability.operations import (
    DatabaseHealthService,
    PrometheusMetricsService,
)
from job_notifier.observability.usage import LLMUsageSnapshot
from job_notifier.persistence.database import Database
from job_notifier.persistence.orm import (
    Base,
    CandidateProfileRow,
    CandidateProfileVersionRow,
    SearchRunRow,
    SearchRunUsageRow,
    UserRow,
)
from job_notifier.persistence.usage import persist_run_usage

_NOW = datetime(2026, 8, 30, 12, 0, tzinfo=UTC)


class _DatabaseAdapter:
    def __init__(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        session = self._sessions()
        try:
            yield session
        finally:
            await session.close()


@pytest.mark.asyncio
async def test_readiness_requires_database_access_and_exact_alembic_head() -> None:
    adapter = _DatabaseAdapter()
    database = cast(Database, cast(Any, adapter))
    try:
        async with adapter.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
            await connection.execute(
                text("INSERT INTO alembic_version (version_num) VALUES (:revision)"),
                {"revision": DATABASE_SCHEMA_REVISION},
            )
        service = DatabaseHealthService(database, timeout_seconds=1)

        ready = await service.readiness()
        async with adapter.engine.begin() as connection:
            await connection.execute(
                text("UPDATE alembic_version SET version_num = 'stale_revision'")
            )
        stale = await service.readiness()
    finally:
        await adapter.engine.dispose()

    assert ready.ready is True
    assert ready.database is True
    assert ready.migrations is True
    assert stale.ready is False
    assert stale.database is True
    assert stale.migrations is False


@pytest.mark.asyncio
async def test_empty_metrics_are_valid_prometheus_and_contain_required_families() -> None:
    adapter = _DatabaseAdapter()
    database = cast(Database, cast(Any, adapter))
    try:
        async with adapter.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        metrics = await PrometheusMetricsService(database, lookback_days=7).render()
    finally:
        await adapter.engine.dispose()

    assert "job_notifier_search_runs_day 0" in metrics
    assert "job_notifier_provider_error_ratio 0.000000" in metrics
    assert "job_notifier_jobs_hard_filtered_ratio 0.000000" in metrics
    assert "job_notifier_llm_input_tokens_total 0" in metrics
    assert "job_notifier_llm_estimated_cost_usd 0.000000" in metrics
    assert "job_notifier_notification_failure_ratio 0.000000" in metrics


@pytest.mark.asyncio
async def test_run_usage_is_persisted_only_for_its_durable_owner_run() -> None:
    adapter = _DatabaseAdapter()
    database = cast(Database, cast(Any, adapter))
    user_id = UUID(int=1)
    profile_id = UUID(int=2)
    run_id = UUID(int=3)
    snapshot = LLMUsageSnapshot(
        calls=2,
        errors=1,
        duration_ms=500,
        input_tokens=100,
        output_tokens=25,
        total_tokens=125,
        estimated_cost_microusd=45,
        budget_exceeded=False,
    )
    try:
        async with adapter.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with adapter.session() as session:
            session.add(UserRow(id=user_id, created_at=_NOW, updated_at=_NOW))
            session.add(CandidateProfileRow(id=profile_id, user_id=user_id, created_at=_NOW))
            session.add(
                CandidateProfileVersionRow(
                    profile_id=profile_id,
                    version=1,
                    user_id=user_id,
                    content_hash="a" * 64,
                    profile_data={},
                    created_at=_NOW,
                )
            )
            session.add(
                SearchRunRow(
                    id=run_id,
                    user_id=user_id,
                    profile_id=profile_id,
                    profile_version=1,
                    trigger_type="manual",
                    started_at=_NOW,
                    completed_at=_NOW,
                    status="success",
                    queries_generated=0,
                    jobs_received=0,
                    jobs_normalized=0,
                    jobs_duplicate=0,
                    jobs_filtered_out=0,
                    jobs_scored=0,
                    jobs_selected=0,
                    notifications_sent=0,
                    graph_version="test",
                    configuration_version="test",
                )
            )
            await session.commit()

        persisted = await persist_run_usage(
            database,
            user_id=user_id,
            search_run_id=run_id,
            usage=snapshot,
        )
        missing = await persist_run_usage(
            database,
            user_id=user_id,
            search_run_id=UUID(int=999),
            usage=snapshot,
        )
        async with adapter.session() as session:
            row = await session.get(SearchRunUsageRow, run_id)
    finally:
        await adapter.engine.dispose()

    assert persisted is True
    assert missing is False
    assert row is not None
    assert row.total_tokens == 125
    assert row.estimated_cost_microusd == 45
