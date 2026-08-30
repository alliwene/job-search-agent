"""Database readiness and privacy-safe aggregate production metrics."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import select, text

from job_notifier.constants import DATABASE_SCHEMA_REVISION
from job_notifier.persistence.database import Database
from job_notifier.persistence.orm import (
    JobEvaluationRow,
    NotificationRow,
    SearchProviderRunRow,
    SearchRunRow,
    SearchRunUsageRow,
)


@dataclass(frozen=True, slots=True)
class Readiness:
    """Non-sensitive readiness result returned by the public probe."""

    ready: bool
    database: bool
    migrations: bool


class HealthChecker(Protocol):
    """Operational health boundary consumed by the API."""

    async def readiness(self) -> Readiness:
        """Check database reachability and schema currency within a hard timeout."""
        ...


class MetricsReader(Protocol):
    """Aggregate monitoring boundary consumed by the API."""

    async def render(self) -> str:
        """Return Prometheus text without user identifiers or personal content."""
        ...


class DatabaseHealthService:
    """Treat the process as ready only when PostgreSQL is on the expected Alembic head."""

    def __init__(self, database: Database, *, timeout_seconds: float) -> None:
        self._database = database
        self._timeout_seconds = timeout_seconds

    async def readiness(self) -> Readiness:
        try:
            revision = await asyncio.wait_for(
                self._database_revision(),
                timeout=self._timeout_seconds,
            )
        except Exception:
            return Readiness(ready=False, database=False, migrations=False)
        current = revision == DATABASE_SCHEMA_REVISION
        return Readiness(ready=current, database=True, migrations=current)

    async def _database_revision(self) -> str | None:
        async with self._database.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
            return await connection.scalar(text("SELECT version_num FROM alembic_version"))


class PrometheusMetricsService:
    """Render weekly aggregates from durable run history and usage summaries."""

    def __init__(
        self,
        database: Database,
        *,
        lookback_days: int,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._database = database
        self._lookback_days = lookback_days
        self._clock = clock or (lambda: datetime.now(UTC))

    async def render(self) -> str:
        now = self._clock()
        week_start = now - timedelta(days=self._lookback_days)
        day_start = now - timedelta(days=1)
        async with self._database.session() as session:
            runs = list(
                await session.scalars(
                    select(SearchRunRow).where(SearchRunRow.started_at >= week_start)
                )
            )
            run_ids = [run.id for run in runs]
            providers: list[SearchProviderRunRow] = []
            scores: list[int] = []
            notifications: list[str] = []
            usages: list[SearchRunUsageRow] = []
            if run_ids:
                providers = list(
                    await session.scalars(
                        select(SearchProviderRunRow).where(
                            SearchProviderRunRow.search_run_id.in_(run_ids)
                        )
                    )
                )
                scores = list(
                    await session.scalars(
                        select(JobEvaluationRow.total_score).where(
                            JobEvaluationRow.search_run_id.in_(run_ids)
                        )
                    )
                )
                notifications = list(
                    await session.scalars(
                        select(NotificationRow.status).where(
                            NotificationRow.search_run_id.in_(run_ids)
                        )
                    )
                )
                usages = list(
                    await session.scalars(
                        select(SearchRunUsageRow).where(
                            SearchRunUsageRow.search_run_id.in_(run_ids)
                        )
                    )
                )

        run_count = len(runs)
        completed_durations = [
            (run.completed_at - run.started_at).total_seconds()
            for run in runs
            if run.completed_at is not None
        ]
        provider_errors = sum(provider.status == "failed" for provider in providers)
        duplicates = sum(run.jobs_duplicate for run in runs)
        normalized = sum(run.jobs_normalized for run in runs)
        filtered = sum(run.jobs_filtered_out for run in runs)
        llm_calls = sum(usage.llm_calls for usage in usages)
        llm_errors = sum(usage.llm_errors for usage in usages)
        notification_failures = sum(status == "failed" for status in notifications)
        values: tuple[tuple[str, int | float], ...] = (
            ("job_notifier_search_runs_day", sum(run.started_at >= day_start for run in runs)),
            ("job_notifier_search_runs_window", run_count),
            (
                "job_notifier_run_success_ratio",
                _ratio(sum(run.status == "success" for run in runs), run_count),
            ),
            (
                "job_notifier_run_partial_success_ratio",
                _ratio(sum(run.status == "partial_success" for run in runs), run_count),
            ),
            ("job_notifier_run_duration_seconds_avg", _average(completed_durations)),
            ("job_notifier_queries_generated_total", sum(run.queries_generated for run in runs)),
            ("job_notifier_provider_searches_total", len(providers)),
            (
                "job_notifier_provider_latency_seconds_avg",
                _average([provider.duration_ms / 1_000 for provider in providers]),
            ),
            ("job_notifier_provider_error_ratio", _ratio(provider_errors, len(providers))),
            ("job_notifier_jobs_discovered_total", sum(run.jobs_received for run in runs)),
            ("job_notifier_jobs_unique_total", max(normalized - duplicates, 0)),
            ("job_notifier_jobs_duplicate_ratio", _ratio(duplicates, normalized)),
            (
                "job_notifier_jobs_hard_filtered_ratio",
                _ratio(filtered, max(normalized - duplicates, 0)),
            ),
            ("job_notifier_jobs_scored_total", sum(run.jobs_scored for run in runs)),
            ("job_notifier_jobs_selected_total", sum(run.jobs_selected for run in runs)),
            ("job_notifier_job_score_avg", _average(scores)),
            ("job_notifier_llm_calls_total", llm_calls),
            (
                "job_notifier_llm_latency_seconds_avg",
                _average(
                    [
                        usage.llm_duration_ms / 1_000 / usage.llm_calls
                        for usage in usages
                        if usage.llm_calls
                    ]
                ),
            ),
            ("job_notifier_llm_input_tokens_total", sum(usage.input_tokens for usage in usages)),
            ("job_notifier_llm_output_tokens_total", sum(usage.output_tokens for usage in usages)),
            (
                "job_notifier_llm_estimated_cost_usd",
                sum(usage.estimated_cost_microusd for usage in usages) / 1_000_000,
            ),
            ("job_notifier_llm_error_ratio", _ratio(llm_errors, llm_calls)),
            (
                "job_notifier_llm_budget_exceeded_total",
                sum(usage.budget_exceeded for usage in usages),
            ),
            (
                "job_notifier_notifications_sent_total",
                sum(status == "sent" for status in notifications),
            ),
            (
                "job_notifier_notification_failure_ratio",
                _ratio(notification_failures, len(notifications)),
            ),
        )
        lines = [
            f"# aggregation_window_days {self._lookback_days}",
            *(f"{name} {_number(value)}" for name, value in values),
        ]
        return "\n".join(lines) + "\n"


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _average(values: Sequence[int | float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _number(value: int | float) -> str:
    return str(value) if isinstance(value, int) else f"{value:.6f}"


__all__ = [
    "DatabaseHealthService",
    "HealthChecker",
    "MetricsReader",
    "PrometheusMetricsService",
    "Readiness",
]
