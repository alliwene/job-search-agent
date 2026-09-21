"""Reusable behavioral contract for concrete job-search providers."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import httpx
import pytest

from job_notifier.domain.enums import EmploymentType, RemoteEligibilityScope, WorkArrangement
from job_notifier.domain.jobs import (
    JobSearchRequest,
    RawJob,
    SearchQuery,
)
from job_notifier.search.providers.adzuna import AdzunaProvider
from job_notifier.search.providers.himalayas import HimalayasProvider
from job_notifier.search.providers.jooble import JoobleProvider
from job_notifier.search.providers.serpapi import SerpApiProvider
from job_notifier.search.registry import JobSearchProvider

pytestmark = pytest.mark.contract


@dataclass(frozen=True, slots=True)
class _ProviderCase:
    provider: JobSearchProvider
    requests: list[httpx.Request]
    expected_external_id: str


def _request(*, max_results: int = 1) -> JobSearchRequest:
    return JobSearchRequest(
        user_id=UUID(int=1),
        search_run_id=UUID(int=2),
        query=SearchQuery(
            query_id=UUID(int=3),
            terms="Applied AI Engineer Python",
            target_title="Applied AI Engineer",
            location="London",
            rationale="Matches explicit role preferences.",
        ),
        max_results=max_results,
        country="GB",
    )


def _adzuna_payload() -> dict[str, object]:
    base_job = {
        "title": "Applied AI Engineer",
        "company": {"display_name": "Example Corp"},
        "location": {"display_name": "London", "area": ["UK", "London"]},
        "description": "Build reliable AI systems.",
        "created": "2026-08-27T10:30:00Z",
        "salary_min": 150000,
        "salary_max": 190000,
        "contract_time": "full_time",
        "contract_type": "permanent",
        "category": {"label": "IT Jobs", "tag": "it-jobs"},
    }
    return {
        "results": [
            {
                **base_job,
                "id": "adzuna-1",
                "redirect_url": "https://www.adzuna.co.uk/jobs/details/1?utm_source=api",
            },
            {
                **base_job,
                "id": "adzuna-2",
                "redirect_url": "https://www.adzuna.co.uk/jobs/details/2?utm_source=api",
            },
        ]
    }


def _serpapi_payload() -> dict[str, object]:
    job = {
        "title": "Applied AI Engineer",
        "company_name": "Example Corp",
        "location": "London",
        "description": "Build reliable AI systems.",
        "detected_extensions": {
            "posted_at": "1 day ago",
            "schedule_type": "Full-time",
        },
        "apply_options": [{"title": "Example", "link": "https://jobs.example.test/serp-1"}],
    }
    return {
        "jobs_results": [
            {**job, "job_id": "serpapi-1"},
            {**job, "job_id": "serpapi-2"},
        ]
    }


def _himalayas_payload() -> dict[str, object]:
    job = {
        "title": "Applied AI Engineer",
        "excerpt": "Build reliable AI systems.",
        "companyName": "Example Corp",
        "employmentType": "Full Time",
        "minSalary": 150000,
        "maxSalary": 190000,
        "salaryPeriod": "annual",
        "currency": "GBP",
        "locationRestrictions": [{"alpha2": "GB", "name": "United Kingdom"}],
        "timezoneRestrictions": ["UTC+0"],
        "categories": ["Engineering"],
        "description": "Build reliable AI systems.",
        "pubDate": 1788163200000,
    }
    return {
        "jobs": [
            {
                **job,
                "guid": "himalayas-1",
                "applicationLink": "https://himalayas.app/jobs/himalayas-1",
            },
            {
                **job,
                "guid": "himalayas-2",
                "applicationLink": "https://himalayas.app/jobs/himalayas-2",
            },
        ]
    }


def _jooble_payload() -> dict[str, object]:
    base_job = {
        "title": "Applied AI Engineer",
        "location": "London",
        "snippet": "Build reliable AI systems.",
        "salary": "GBP 150000 - 190000 per year",
        "source": "Example Careers",
        "type": "Full-time",
        "company": "Example Corp",
        "updated": "2026-08-27T10:30:00Z",
    }
    return {
        "totalCount": 2,
        "jobs": [
            {
                **base_job,
                "id": "jooble-1",
                "link": "https://uk.jooble.org/jdp/1",
            },
            {
                **base_job,
                "id": "jooble-2",
                "link": "https://uk.jooble.org/jdp/2",
            },
        ],
    }


@pytest.fixture(params=("adzuna", "serpapi", "himalayas", "jooble"))
async def provider_case(request: pytest.FixtureRequest) -> AsyncIterator[_ProviderCase]:
    requests: list[httpx.Request] = []

    provider_name = str(request.param)
    payloads = {
        "adzuna": _adzuna_payload(),
        "serpapi": _serpapi_payload(),
        "himalayas": _himalayas_payload(),
        "jooble": _jooble_payload(),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payloads[provider_name])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        providers: dict[str, JobSearchProvider] = {
            "adzuna": AdzunaProvider(
                client=client,
                app_id="test-app",
                app_key="test-key",
                request_timeout_seconds=2,
            ),
            "serpapi": SerpApiProvider(
                client=client,
                api_key="test-key",
                default_country="GB",
                default_location="United Kingdom",
                request_timeout_seconds=2,
            ),
            "himalayas": HimalayasProvider(
                client=client,
                default_country="GB",
                request_timeout_seconds=2,
            ),
            "jooble": JoobleProvider(
                client=client,
                api_key="test-key",
                default_country="GB",
                default_location="London",
                request_timeout_seconds=2,
                base_url="https://uk.jooble.org",
            ),
        }
        yield _ProviderCase(
            provider=providers[provider_name],
            requests=requests,
            expected_external_id=f"{provider_name}-1",
        )


def test_provider_name_is_a_stable_lowercase_identifier(provider_case: _ProviderCase) -> None:
    assert provider_case.provider.name
    assert provider_case.provider.name == provider_case.provider.name.casefold()


@pytest.mark.asyncio
async def test_provider_returns_only_bounded_provider_neutral_jobs(
    provider_case: _ProviderCase,
) -> None:
    jobs = await provider_case.provider.search(_request(max_results=1))

    assert len(jobs) == 1
    assert all(isinstance(job, RawJob) for job in jobs)
    assert all(job.provider == provider_case.provider.name for job in jobs)
    assert jobs[0].external_id == provider_case.expected_external_id
    assert jobs[0].external_id_is_stable is True
    if jobs[0].provider != "himalayas":
        assert jobs[0].country == "GB"
    assert jobs[0].employment_type is EmploymentType.FULL_TIME
    if jobs[0].provider != "serpapi":
        assert jobs[0].salary_currency == "GBP"
    assert jobs[0].posted_at is not None and jobs[0].posted_at.utcoffset() is not None
    if jobs[0].provider == "himalayas":
        assert jobs[0].remote_type is WorkArrangement.REMOTE
        assert jobs[0].remote_eligibility_scope is RemoteEligibilityScope.RESTRICTED
        assert jobs[0].remote_eligible_countries == ("GB",)


@pytest.mark.asyncio
async def test_provider_translates_the_common_request_contract(
    provider_case: _ProviderCase,
) -> None:
    await provider_case.provider.search(_request())

    request = provider_case.requests[0]
    if provider_case.provider.name == "adzuna":
        assert request.url.path == "/v1/api/jobs/gb/search/1"
        assert request.url.params["what"] == "Applied AI Engineer"
        assert request.url.params["where"] == "London"
        assert request.url.params["results_per_page"] == "1"
    elif provider_case.provider.name == "serpapi":
        assert request.url.path == "/search.json"
        assert request.url.params["engine"] == "google_jobs"
        assert request.url.params["q"] == "Applied AI Engineer"
        assert request.url.params["location"] == "London"
        assert request.url.params["gl"] == "gb"
    elif provider_case.provider.name == "himalayas":
        assert request.url.path == "/jobs/api/search"
        assert request.url.params["q"] == "Applied AI Engineer"
        assert request.url.params["country"] == "GB"
        assert request.url.params["exclude_worldwide"] == "false"
    else:
        assert request.method == "POST"
        assert request.url.path == "/api/test-key"
        payload = json.loads(request.content)
        assert payload["keywords"] == "Applied AI Engineer"
        assert payload["location"] == "London"
        assert payload["ResultOnPage"] == 1


@pytest.mark.asyncio
async def test_provider_preserves_stable_external_identity(provider_case: _ProviderCase) -> None:
    first = await provider_case.provider.search(_request())
    repeated = await provider_case.provider.search(_request())

    assert first[0].external_id == repeated[0].external_id
