"""Reusable behavioral contract for concrete job-search providers."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

import httpx
import pytest

from job_notifier.domain.enums import EmploymentType
from job_notifier.domain.models import JobSearchRequest, RawJob, SearchQuery
from job_notifier.domain.protocols import JobSearchProvider
from job_notifier.search.providers.adzuna import AdzunaProvider

pytestmark = pytest.mark.contract


@dataclass(frozen=True, slots=True)
class _ProviderCase:
    provider: JobSearchProvider
    requests: list[httpx.Request]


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


def _payload() -> dict[str, object]:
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


@pytest.fixture
async def provider_case() -> AsyncIterator[_ProviderCase]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_payload())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        yield _ProviderCase(
            provider=AdzunaProvider(
                client=client,
                app_id="test-app",
                app_key="test-key",
                request_timeout_seconds=2,
            ),
            requests=requests,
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
    assert jobs[0].external_id == "adzuna-1"
    assert jobs[0].external_id_is_stable is True
    assert jobs[0].country == "GB"
    assert jobs[0].employment_type is EmploymentType.FULL_TIME
    assert jobs[0].salary_currency == "GBP"
    assert jobs[0].posted_at is not None and jobs[0].posted_at.utcoffset() is not None


@pytest.mark.asyncio
async def test_provider_translates_the_common_request_contract(
    provider_case: _ProviderCase,
) -> None:
    await provider_case.provider.search(_request())

    request = provider_case.requests[0]
    assert request.url.path == "/v1/api/jobs/gb/search/1"
    assert request.url.params["what"] == "Applied AI Engineer Python"
    assert request.url.params["where"] == "London"
    assert request.url.params["results_per_page"] == "1"


@pytest.mark.asyncio
async def test_provider_preserves_stable_external_identity(provider_case: _ProviderCase) -> None:
    first = await provider_case.provider.search(_request())
    repeated = await provider_case.provider.search(_request())

    assert first[0].external_id == repeated[0].external_id
