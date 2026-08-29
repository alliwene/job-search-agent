"""Production composition root for Phase 3 job search."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx

from job_notifier.config import Settings
from job_notifier.search.exceptions import ProviderConfigurationError
from job_notifier.search.providers.adzuna import AdzunaProvider
from job_notifier.search.registry import ProviderRegistration, ProviderRegistry
from job_notifier.search.service import JobSearchService


@asynccontextmanager
async def create_job_search_service(settings: Settings) -> AsyncIterator[JobSearchService]:
    """Own provider HTTP clients and yield a configured search service."""
    search = settings.search
    registry = ProviderRegistry()
    if not search.adzuna_enabled:
        yield JobSearchService(registry=registry)
        return
    if (
        search.adzuna_app_id is None
        or search.adzuna_app_key is None
        or not search.adzuna_app_id.get_secret_value().strip()
        or not search.adzuna_app_key.get_secret_value().strip()
    ):
        raise ProviderConfigurationError(
            "ADZUNA_APP_ID and ADZUNA_APP_KEY are required when Adzuna is enabled"
        )

    timeout = httpx.Timeout(
        connect=search.connect_timeout_seconds,
        read=search.read_timeout_seconds,
        write=search.read_timeout_seconds,
        pool=search.connect_timeout_seconds,
    )
    async with httpx.AsyncClient(
        follow_redirects=False,
        timeout=timeout,
        headers={"User-Agent": "job-notifier-search/0.1"},
    ) as client:
        provider = AdzunaProvider(
            client=client,
            app_id=search.adzuna_app_id.get_secret_value(),
            app_key=search.adzuna_app_key.get_secret_value(),
            default_country=search.adzuna_country,
            request_timeout_seconds=search.provider_timeout_seconds,
            max_response_bytes=search.adzuna_max_response_bytes,
        )
        registry.register(
            ProviderRegistration(
                provider=provider,
                priority=search.adzuna_priority,
                timeout_seconds=search.provider_timeout_seconds,
                max_results=search.adzuna_max_results,
                country=search.adzuna_country,
                minimum_interval_seconds=search.adzuna_minimum_interval_seconds,
            )
        )
        yield JobSearchService(registry=registry)
