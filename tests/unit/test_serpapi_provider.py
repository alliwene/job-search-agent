"""Adapter-specific SerpApi behavior and failure classification."""

from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest

from job_notifier.config import SearchSettings, Settings
from job_notifier.domain.enums import EmploymentType, WorkArrangement
from job_notifier.domain.jobs import (
    JobSearchRequest,
    SearchQuery,
)
from job_notifier.search.exceptions import (
    ProviderConfigurationError,
    ProviderResponseError,
    ProviderTimeoutError,
)
from job_notifier.search.factory import create_job_search_service
from job_notifier.search.providers.serpapi import SerpApiProvider

_NOW = datetime(2026, 8, 30, 12, 0, tzinfo=UTC)


def _request() -> JobSearchRequest:
    return JobSearchRequest(
        user_id=UUID(int=1),
        search_run_id=UUID(int=2),
        query=SearchQuery(
            query_id=UUID(int=3),
            terms="Python Engineer",
            target_title="Python Engineer",
            remote_only=True,
            rationale="Explicit desired role.",
        ),
        country="NG",
    )


@pytest.mark.asyncio
async def test_serpapi_translates_remote_job_and_relative_posted_time() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "jobs_results": [
                    {
                        "job_id": "job-1",
                        "title": "Python Engineer",
                        "company_name": "Lagos Tech",
                        "location": "Lagos, Nigeria",
                        "description": "Remote Python role.",
                        "apply_options": [
                            {
                                "title": "Employer",
                                "link": "https://jobs.example.test/job-1",
                            }
                        ],
                        "detected_extensions": {
                            "posted_at": "2 days ago",
                            "schedule_type": "Full-time",
                            "work_from_home": True,
                        },
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        jobs = await SerpApiProvider(
            client=client,
            api_key="secret",
            clock=lambda: _NOW,
        ).search(_request())

    assert requests[0].url.params["q"] == "Python Engineer"
    assert requests[0].url.params["location"] == "Nigeria"
    assert jobs[0].country == "NG"
    assert jobs[0].remote_type is WorkArrangement.REMOTE
    assert jobs[0].employment_type is EmploymentType.FULL_TIME
    assert jobs[0].posted_at == datetime(2026, 8, 28, 12, 0, tzinfo=UTC)


@pytest.mark.asyncio
async def test_serpapi_does_not_reuse_default_location_for_another_user_country() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"jobs_results": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = SerpApiProvider(
            client=client,
            api_key="secret",
            default_country="NG",
            default_location="Nigeria",
        )
        await provider.search(_request().model_copy(update={"country": "GB"}))

    assert requests[0].url.params["gl"] == "gb"
    assert requests[0].url.params["location"] == "GB"


@pytest.mark.asyncio
async def test_serpapi_keeps_valid_jobs_when_one_result_is_incomplete() -> None:
    response = {
        "jobs_results": [
            {
                "job_id": "job-1",
                "title": "Python Engineer",
                "company_name": "Lagos Tech",
                "share_link": "https://jobs.example.test/job-1",
            },
            {
                "job_id": "job-2",
                "title": "Platform Engineer",
                "company_name": "Missing Link Ltd",
                "description": "This result has no usable application URL.",
            },
        ]
    }

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    ) as client:
        jobs = await SerpApiProvider(client=client, api_key="secret").search(_request())

    assert len(jobs) == 1
    assert jobs[0].external_id == "job-1"
    assert jobs[0].description == "Python Engineer at Lagos Tech"


@pytest.mark.asyncio
async def test_serpapi_treats_successful_empty_results_as_success() -> None:
    response = {
        "search_metadata": {"status": "Success"},
        "jobs_results": [],
        "error": "Google hasn't returned any results for this query.",
    }

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    ) as client:
        jobs = await SerpApiProvider(client=client, api_key="secret").search(_request())

    assert jobs == ()


@pytest.mark.asyncio
async def test_serpapi_reports_safe_detail_for_failed_search() -> None:
    response = {
        "search_metadata": {"status": "Error"},
        "error": "Invalid location parameter; api_key=private-key",
    }

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    ) as client:
        with pytest.raises(ProviderResponseError) as captured:
            await SerpApiProvider(client=client, api_key="secret").search(_request())

    assert "Invalid location parameter" in str(captured.value)
    assert "private-key" not in str(captured.value)


@pytest.mark.asyncio
async def test_serpapi_requires_key_and_classifies_timeout_and_api_error() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200))
    ) as client:
        with pytest.raises(ProviderConfigurationError, match="key"):
            SerpApiProvider(client=client, api_key="")

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as client:
        provider = SerpApiProvider(client=client, api_key="private-key")
        with pytest.raises(ProviderTimeoutError) as captured:
            await provider.search(_request())
        assert "private" not in str(captured.value)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"error": "bad key"}))
    ) as client:
        provider = SerpApiProvider(client=client, api_key="private-key")
        with pytest.raises(ProviderResponseError, match="API error"):
            await provider.search(_request())


@pytest.mark.asyncio
async def test_search_factory_requires_only_credentials_for_enabled_providers() -> None:
    with pytest.raises(ProviderConfigurationError, match="SERPAPI_API_KEY"):
        async with create_job_search_service(Settings(search=SearchSettings(serpapi_enabled=True))):
            pytest.fail("factory must reject a missing SerpApi key")

    async with create_job_search_service(Settings(search=SearchSettings(himalayas_enabled=True))):
        pass
