"""Production composition root for Phase 3 job search."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx

from job_notifier.config import Settings
from job_notifier.search.exceptions import ProviderConfigurationError
from job_notifier.search.providers.adzuna import AdzunaProvider
from job_notifier.search.providers.himalayas import HimalayasProvider
from job_notifier.search.providers.jooble import JoobleProvider
from job_notifier.search.providers.serpapi import SerpApiProvider
from job_notifier.search.registry import ProviderRegistration, ProviderRegistry
from job_notifier.search.service import JobSearchService


@asynccontextmanager
async def create_job_search_service(settings: Settings) -> AsyncIterator[JobSearchService]:
    """Own provider HTTP clients and yield a configured search service."""
    search = settings.search
    registry = ProviderRegistry()
    if not any(
        (
            search.adzuna_enabled,
            search.serpapi_enabled,
            search.himalayas_enabled,
            search.jooble_enabled,
        )
    ):
        yield JobSearchService(registry=registry)
        return
    if search.adzuna_enabled and (
        search.adzuna_app_id is None
        or search.adzuna_app_key is None
        or not search.adzuna_app_id.get_secret_value().strip()
        or not search.adzuna_app_key.get_secret_value().strip()
    ):
        raise ProviderConfigurationError(
            "ADZUNA_APP_ID and ADZUNA_APP_KEY are required when Adzuna is enabled"
        )
    if search.serpapi_enabled and (
        search.serpapi_api_key is None or not search.serpapi_api_key.get_secret_value().strip()
    ):
        raise ProviderConfigurationError("SERPAPI_API_KEY is required when SerpApi is enabled")
    if search.jooble_enabled and (
        search.jooble_api_key is None or not search.jooble_api_key.get_secret_value().strip()
    ):
        raise ProviderConfigurationError("JOOBLE_API_KEY is required when Jooble is enabled")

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
        if search.serpapi_enabled:
            assert search.serpapi_api_key is not None
            registry.register(
                ProviderRegistration(
                    provider=SerpApiProvider(
                        client=client,
                        api_key=search.serpapi_api_key.get_secret_value(),
                        default_country=search.serpapi_country,
                        default_location=search.serpapi_location,
                        language=search.serpapi_language,
                        request_timeout_seconds=search.serpapi_timeout_seconds,
                        max_response_bytes=search.serpapi_max_response_bytes,
                    ),
                    priority=search.serpapi_priority,
                    timeout_seconds=search.serpapi_timeout_seconds + 5.0,
                    max_results=search.serpapi_max_results,
                    country=search.serpapi_country,
                    location=search.serpapi_location,
                    minimum_interval_seconds=search.serpapi_minimum_interval_seconds,
                )
            )
        if search.jooble_enabled:
            assert search.jooble_api_key is not None
            registry.register(
                ProviderRegistration(
                    provider=JoobleProvider(
                        client=client,
                        api_key=search.jooble_api_key.get_secret_value(),
                        default_country=search.jooble_country,
                        default_location=search.jooble_location,
                        request_timeout_seconds=search.jooble_timeout_seconds,
                        max_response_bytes=search.jooble_max_response_bytes,
                        base_url=search.jooble_base_url,
                    ),
                    priority=search.jooble_priority,
                    timeout_seconds=search.jooble_timeout_seconds + 5.0,
                    max_results=search.jooble_max_results,
                    country=search.jooble_country,
                    location=search.jooble_location,
                    minimum_interval_seconds=search.jooble_minimum_interval_seconds,
                )
            )
        if search.himalayas_enabled:
            registry.register(
                ProviderRegistration(
                    provider=HimalayasProvider(
                        client=client,
                        default_country=search.himalayas_country,
                        request_timeout_seconds=search.provider_timeout_seconds,
                        max_response_bytes=search.himalayas_max_response_bytes,
                    ),
                    priority=search.himalayas_priority,
                    timeout_seconds=search.provider_timeout_seconds,
                    max_results=search.himalayas_max_results,
                    country=search.himalayas_country,
                    minimum_interval_seconds=search.himalayas_minimum_interval_seconds,
                )
            )
        if search.adzuna_enabled:
            assert search.adzuna_app_id is not None
            assert search.adzuna_app_key is not None
            registry.register(
                ProviderRegistration(
                    provider=AdzunaProvider(
                        client=client,
                        app_id=search.adzuna_app_id.get_secret_value(),
                        app_key=search.adzuna_app_key.get_secret_value(),
                        default_country=search.adzuna_country,
                        request_timeout_seconds=search.provider_timeout_seconds,
                        max_response_bytes=search.adzuna_max_response_bytes,
                    ),
                    priority=search.adzuna_priority,
                    timeout_seconds=search.provider_timeout_seconds,
                    max_results=search.adzuna_max_results,
                    country=search.adzuna_country,
                    minimum_interval_seconds=search.adzuna_minimum_interval_seconds,
                )
            )
        yield JobSearchService(registry=registry)
