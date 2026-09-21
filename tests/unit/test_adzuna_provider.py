"""Adapter-specific failure tests for the Adzuna provider."""

from uuid import UUID

import httpx
import pytest

from job_notifier.config import SearchSettings, Settings
from job_notifier.domain.jobs import (
    JobSearchRequest,
    SearchQuery,
)
from job_notifier.search.exceptions import (
    ProviderConfigurationError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTimeoutError,
)
from job_notifier.search.factory import create_job_search_service
from job_notifier.search.providers.adzuna import AdzunaProvider


def _request() -> JobSearchRequest:
    return JobSearchRequest(
        user_id=UUID(int=1),
        search_run_id=UUID(int=2),
        query=SearchQuery(
            query_id=UUID(int=3),
            terms="Python Engineer",
            target_title="Python Engineer",
            rationale="Explicit desired role.",
        ),
    )


@pytest.mark.asyncio
async def test_provider_requires_credentials() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(ProviderConfigurationError, match="required"):
            AdzunaProvider(client=client, app_id="", app_key="")


@pytest.mark.asyncio
async def test_provider_keeps_remote_search_query_title_only() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"results": []})

    request = _request().model_copy(
        update={"query": _request().query.model_copy(update={"remote_only": True})}
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await AdzunaProvider(
            client=client,
            app_id="test-id",
            app_key="test-key",
        ).search(request)

    assert requests[0].url.params["what"] == "Python Engineer"


@pytest.mark.asyncio
async def test_search_factory_requires_credentials_when_adzuna_is_enabled() -> None:
    settings = Settings(search=SearchSettings(adzuna_enabled=True))

    with pytest.raises(ProviderConfigurationError, match="ADZUNA_APP_ID"):
        async with create_job_search_service(settings):
            pytest.fail("factory must reject missing provider credentials")


@pytest.mark.asyncio
async def test_provider_classifies_timeout_without_exposing_credentials() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = AdzunaProvider(client=client, app_id="private-id", app_key="private-key")

        with pytest.raises(ProviderTimeoutError) as captured:
            await provider.search(_request())

    assert "private" not in str(captured.value)


@pytest.mark.asyncio
async def test_provider_classifies_http_and_schema_failures() -> None:
    responses = iter(
        (
            httpx.Response(429, json={"error": "rate limited"}),
            httpx.Response(200, json={"unexpected": []}),
        )
    )

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return next(responses)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = AdzunaProvider(client=client, app_id="private-id", app_key="private-key")

        with pytest.raises(ProviderRequestError, match="HTTP 429"):
            await provider.search(_request())
        with pytest.raises(ProviderResponseError, match="invalid"):
            await provider.search(_request())


@pytest.mark.asyncio
async def test_provider_enforces_streamed_response_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b'{"results": []}')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = AdzunaProvider(
            client=client,
            app_id="test-id",
            app_key="test-key",
            max_response_bytes=5,
        )

        with pytest.raises(ProviderResponseError, match="byte limit"):
            await provider.search(_request())
