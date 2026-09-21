"""Adapter-specific Jooble request, mapping, and failure tests."""

import json
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest

from job_notifier.config import SearchSettings, Settings
from job_notifier.domain.enums import EmploymentType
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
from job_notifier.search.providers.jooble import JoobleProvider


def _request(*, country: str = "NG", location: str | None = "Lagos, Nigeria") -> JobSearchRequest:
    return JobSearchRequest(
        user_id=UUID(int=1),
        search_run_id=UUID(int=2),
        query=SearchQuery(
            query_id=UUID(int=3),
            terms="Python Engineer remote fintech",
            target_title="Python Engineer",
            location=location,
            rationale="Explicit desired role.",
        ),
        max_results=2,
        country=country,
    )


@pytest.mark.asyncio
async def test_jooble_posts_title_and_location_and_maps_valid_jobs() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "totalCount": 1,
                "jobs": [
                    {
                        "id": 123,
                        "title": "Python Engineer",
                        "location": "Lagos, Nigeria",
                        "snippet": "Build reliable Python services.",
                        "salary": "NGN 18,000,000 - 24,000,000 per year",
                        "source": "Example Careers",
                        "type": "Full-time",
                        "link": "https://ng.jooble.org/jdp/123",
                        "company": "Example Ltd",
                        "updated": "2026-08-31T12:00:00Z",
                    }
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        jobs = await JoobleProvider(client=client, api_key="private-key").search(_request())

    request = requests[0]
    payload = json.loads(request.content)
    assert request.method == "POST"
    assert request.url.path == "/api/private-key"
    assert payload == {
        "keywords": "Python Engineer",
        "location": "Lagos, Nigeria",
        "page": 1,
        "ResultOnPage": 2,
        "companysearch": False,
    }
    assert len(jobs) == 1
    assert jobs[0].external_id == "123"
    assert jobs[0].external_id_is_stable is True
    assert jobs[0].country == "NG"
    assert jobs[0].company_name == "Example Ltd"
    assert jobs[0].employment_type is EmploymentType.FULL_TIME
    assert jobs[0].salary_min == 18_000_000
    assert jobs[0].salary_max == 24_000_000
    assert jobs[0].salary_currency == "NGN"
    assert jobs[0].posted_at == datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
    assert jobs[0].payload["attribution"] == "Jooble"


@pytest.mark.asyncio
async def test_jooble_uses_market_fallback_and_skips_other_countries() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"totalCount": 0, "jobs": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = JoobleProvider(
            client=client,
            api_key="private-key",
            default_country="NG",
            default_location="Nigeria",
        )
        assert await provider.search(_request(location="Remote")) == ()
        assert await provider.search(_request(country="GB", location="London")) == ()

    assert len(requests) == 1
    assert json.loads(requests[0].content)["location"] == "Nigeria"


@pytest.mark.asyncio
async def test_jooble_keeps_valid_jobs_when_one_listing_is_incomplete() -> None:
    response = {
        "totalCount": 2,
        "jobs": [
            {
                "id": "valid",
                "title": "Python Engineer",
                "location": "Lagos",
                "snippet": "Build APIs.",
                "link": "https://ng.jooble.org/jdp/valid",
                "company": "Example Ltd",
                "updated": "2026-08-31T12:00:00Z",
            },
            {
                "id": "invalid",
                "title": "Missing company and link",
                "location": "Lagos",
            },
        ],
    }
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    ) as client:
        jobs = await JoobleProvider(client=client, api_key="private-key").search(_request())

    assert [job.external_id for job in jobs] == ["valid"]


@pytest.mark.asyncio
async def test_jooble_retains_ambiguous_salary_text_without_inventing_currency() -> None:
    response = {
        "totalCount": 1,
        "jobs": [
            {
                "id": "salary-without-currency",
                "title": "Python Engineer",
                "location": "Lagos",
                "snippet": "Build APIs.",
                "salary": "50000 per year",
                "link": "https://ng.jooble.org/jdp/salary-without-currency",
                "company": "Example Ltd",
            }
        ],
    }
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    ) as client:
        jobs = await JoobleProvider(client=client, api_key="private-key").search(_request())

    assert jobs[0].salary_min is None
    assert jobs[0].salary_max is None
    assert jobs[0].salary_currency is None
    assert jobs[0].payload["salary_text"] == "50000 per year"


@pytest.mark.asyncio
async def test_jooble_rejects_schema_drift_but_accepts_an_explicit_empty_result() -> None:
    responses = iter(
        (
            httpx.Response(200, json={"unexpected": []}),
            httpx.Response(200, json={"totalCount": 1, "jobs": [{"id": "bad"}]}),
            httpx.Response(200, json={"totalCount": 0, "jobs": []}),
        )
    )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: next(responses))
    ) as client:
        provider = JoobleProvider(client=client, api_key="private-key")
        with pytest.raises(ProviderResponseError, match="invalid"):
            await provider.search(_request())
        with pytest.raises(ProviderResponseError, match="required fields"):
            await provider.search(_request())
        assert await provider.search(_request()) == ()


@pytest.mark.asyncio
async def test_jooble_validates_configuration_and_classifies_safe_failures() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200))
    ) as client:
        with pytest.raises(ProviderConfigurationError, match="API key"):
            JoobleProvider(client=client, api_key="")
        with pytest.raises(ProviderConfigurationError, match="base URL"):
            JoobleProvider(client=client, api_key="private-key", base_url="not-a-url")

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private upstream detail", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as client:
        provider = JoobleProvider(client=client, api_key="private-key")
        with pytest.raises(ProviderTimeoutError) as captured:
            await provider.search(_request())
        assert "private-key" not in str(captured.value)
        assert "upstream detail" not in str(captured.value)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(403, json={"error": "private-key is invalid"})
        )
    ) as client:
        with pytest.raises(ProviderRequestError, match="HTTP 403") as captured:
            await JoobleProvider(client=client, api_key="private-key").search(_request())
        assert "private-key" not in str(captured.value)


@pytest.mark.asyncio
async def test_jooble_enforces_streamed_response_limit() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b'{"totalCount":0,"jobs":[]}')
        )
    ) as client:
        provider = JoobleProvider(
            client=client,
            api_key="private-key",
            max_response_bytes=5,
        )
        with pytest.raises(ProviderResponseError, match="byte limit"):
            await provider.search(_request())


@pytest.mark.asyncio
async def test_search_factory_requires_jooble_key_only_when_enabled() -> None:
    with pytest.raises(ProviderConfigurationError, match="JOOBLE_API_KEY"):
        async with create_job_search_service(Settings(search=SearchSettings(jooble_enabled=True))):
            pytest.fail("factory must reject a missing Jooble key")

    async with create_job_search_service(Settings(search=SearchSettings())):
        pass
