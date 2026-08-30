"""Production composition for one invocation of the reusable graph."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from job_notifier.config import Settings
from job_notifier.domain.enums import TriggerType
from job_notifier.graph.context import (
    NotificationCoordinator,
    RunContext,
    ServiceContainer,
)
from job_notifier.graph.profile_loader import create_profile_loader
from job_notifier.llm.factory import create_search_query_generator
from job_notifier.persistence.database import Database
from job_notifier.persistence.history import create_search_history_service
from job_notifier.scoring.factory import create_job_scoring_service
from job_notifier.search.factory import create_job_search_service


@asynccontextmanager
async def create_run_context(
    *,
    settings: Settings,
    database: Database,
    user_id: UUID,
    search_run_id: UUID,
    schedule_id: UUID | None,
    trigger_type: TriggerType,
    notifications: NotificationCoordinator | None = None,
) -> AsyncIterator[RunContext]:
    """Own external clients and yield the typed dependencies for one graph invocation."""
    async with (
        create_search_query_generator(settings.llm) as query_generator,
        create_job_search_service(settings) as search,
        create_job_scoring_service(settings=settings) as scoring,
    ):
        yield RunContext(
            user_id=user_id,
            search_run_id=search_run_id,
            schedule_id=schedule_id,
            trigger_type=trigger_type,
            services=ServiceContainer(
                profiles=create_profile_loader(
                    database,
                    historical_job_lookback_days=(settings.search.historical_job_lookback_days),
                    max_historical_jobs=settings.search.max_historical_jobs,
                ),
                query_generator=query_generator,
                search=search,
                scoring=scoring,
                history=create_search_history_service(database),
                notifications=notifications,
            ),
            max_queries=settings.search.max_queries,
            max_results_per_query=settings.search.adzuna_max_results,
            country=settings.search.adzuna_country,
            configuration_version=settings.configuration_version,
            environment=settings.environment.value,
            langsmith_trace_id=(search_run_id if settings.langsmith.tracing else None),
        )
