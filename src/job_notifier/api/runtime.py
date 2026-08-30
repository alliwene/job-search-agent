"""Composition and resource ownership for the FastAPI management process."""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import httpx

from job_notifier.api.management import ManagementService
from job_notifier.auth.service import IdentityService
from job_notifier.auth.verifier import (
    AccessTokenVerifier,
    Auth0AccessTokenVerifier,
    DisabledAccessTokenVerifier,
    JwksKeyResolver,
)
from job_notifier.config import Settings
from job_notifier.observability.operations import (
    DatabaseHealthService,
    HealthChecker,
    MetricsReader,
    PrometheusMetricsService,
)
from job_notifier.persistence.database import Database
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork
from job_notifier.personalization.factory import create_personalization_service
from job_notifier.personalization.service import PersonalizationService
from job_notifier.scheduling.dispatcher import DueScheduleDispatcher
from job_notifier.scheduling.executor import SearchRunExecutor, create_search_run_executor
from job_notifier.scheduling.manual import ManualRunService
from job_notifier.scheduling.models import DispatchBatchResult, RunDispatchResult
from job_notifier.scheduling.service import ScheduleService

CloseCallback = Callable[[], Awaitable[None]]
PersonalizationFactory = Callable[[], AbstractAsyncContextManager[PersonalizationService]]


class ManualRunner(Protocol):
    """API-facing manual-run operation."""

    async def run_now(self, *, user_id: UUID) -> RunDispatchResult:
        """Execute one owner-resolved run."""
        ...


class ScheduleDispatcher(Protocol):
    """API-facing machine dispatch operation."""

    async def dispatch_due(self) -> DispatchBatchResult:
        """Claim and execute one finite due batch."""
        ...


@dataclass(slots=True)
class ApiRuntime:
    """Application services stored in app state, with one explicit close boundary."""

    settings: Settings
    verifier: AccessTokenVerifier
    identities: IdentityService
    management: ManagementService
    schedules: ScheduleService
    manual_runs: ManualRunner
    dispatcher: ScheduleDispatcher
    personalization_factory: PersonalizationFactory
    health: HealthChecker | None = None
    metrics: MetricsReader | None = None
    close_callback: CloseCallback | None = None

    async def close(self) -> None:
        """Release only resources owned by this runtime."""
        if self.close_callback is not None:
            await self.close_callback()


def create_api_runtime(settings: Settings) -> ApiRuntime:
    """Compose production API services without placing auth in worker code paths."""
    database = Database(settings.database)

    def unit_of_work_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(database.session_factory)

    jwks_client: httpx.AsyncClient | None = None
    if settings.auth.required:
        jwks_client = httpx.AsyncClient(timeout=settings.auth.jwks_timeout_seconds)
        verifier: AccessTokenVerifier = Auth0AccessTokenVerifier(
            settings=settings.auth,
            keys=JwksKeyResolver(
                client=jwks_client,
                jwks_url=settings.auth.jwks_url,
                algorithm=settings.auth.algorithm,
                ttl_seconds=settings.auth.jwks_cache_ttl_seconds,
                max_keys=settings.auth.jwks_max_keys,
                max_response_bytes=settings.auth.jwks_max_response_bytes,
            ),
        )
    else:
        verifier = DisabledAccessTokenVerifier()

    executor = create_search_run_executor(settings=settings, database=database)
    schedules = ScheduleService(unit_of_work_factory=unit_of_work_factory)
    manual_runs: ManualRunner = ManualRunService(executor=executor)
    dispatcher: ScheduleDispatcher = DueScheduleDispatcher(
        schedules=schedules,
        executor=executor,
        batch_size=settings.scheduling.batch_size,
        max_concurrency=settings.scheduling.max_concurrency,
        run_timeout_seconds=settings.scheduling.run_timeout_seconds,
        claim_lease_seconds=settings.scheduling.claim_lease_seconds,
    )

    async def close() -> None:
        try:
            _close_executor(executor)
        finally:
            try:
                if jwks_client is not None:
                    await jwks_client.aclose()
            finally:
                await database.dispose()

    return ApiRuntime(
        settings=settings,
        verifier=verifier,
        identities=IdentityService(
            unit_of_work_factory=unit_of_work_factory,
            provider=settings.auth.provider,
            auto_provision_users=settings.auth.auto_provision_users,
        ),
        management=ManagementService(unit_of_work_factory=unit_of_work_factory),
        schedules=schedules,
        manual_runs=manual_runs,
        dispatcher=dispatcher,
        personalization_factory=lambda: create_personalization_service(
            settings=settings,
            database=database,
        ),
        health=DatabaseHealthService(
            database,
            timeout_seconds=settings.server.healthcheck_timeout_seconds,
        ),
        metrics=PrometheusMetricsService(
            database,
            lookback_days=settings.monitoring.lookback_days,
        ),
        close_callback=close,
    )


def _close_executor(executor: SearchRunExecutor) -> None:
    close = getattr(executor, "close", None)
    if callable(close):
        close()


__all__ = [
    "ApiRuntime",
    "ManualRunner",
    "PersonalizationFactory",
    "ScheduleDispatcher",
    "create_api_runtime",
]
