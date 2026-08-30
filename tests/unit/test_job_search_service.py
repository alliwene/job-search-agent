"""Tests for failure-isolated provider search orchestration."""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import pytest

from job_notifier.domain.models import (
    JobSearchRequest,
    ProviderSearchTarget,
    RawJob,
    SearchQuery,
)
from job_notifier.search.exceptions import AllProvidersFailedError, ProviderRequestError
from job_notifier.search.models import ProviderSearchStatus
from job_notifier.search.normalization import JobNormalizer
from job_notifier.search.registry import ProviderRegistration, ProviderRegistry
from job_notifier.search.service import JobSearchService

_NOW = datetime(2026, 8, 28, 8, 0, tzinfo=UTC)


class _Provider:
    def __init__(
        self,
        name: str,
        *,
        jobs: Sequence[RawJob] = (),
        error: Exception | None = None,
    ) -> None:
        self._name = name
        self._jobs = jobs
        self._error = error
        self.requests: list[JobSearchRequest] = []

    @property
    def name(self) -> str:
        return self._name

    async def search(self, request: JobSearchRequest) -> Sequence[RawJob]:
        self.requests.append(request)
        if self._error:
            raise self._error
        return self._jobs


def _request(*, max_results: int = 20) -> JobSearchRequest:
    return JobSearchRequest(
        user_id=UUID(int=1),
        search_run_id=UUID(int=2),
        query=SearchQuery(
            query_id=UUID(int=3),
            terms="Applied AI Engineer Python",
            target_title="Applied AI Engineer",
            rationale="Matches explicit preferences.",
        ),
        max_results=max_results,
    )


def _raw(provider: str, external_id: str, *, url: str | None = None) -> RawJob:
    return RawJob(
        provider=provider,
        external_id=external_id,
        external_id_is_stable=True,
        title="Applied AI Engineer",
        company_name="Example Corp",
        location="Remote",
        description="Build reliable AI systems.",
        url=url or f"https://{provider}.example/jobs/{external_id}",
    )


@pytest.mark.asyncio
async def test_service_isolates_one_provider_failure_and_applies_runtime_bounds() -> None:
    failed = _Provider("failed", error=ProviderRequestError("unavailable"))
    successful = _Provider("working", jobs=(_raw("working", "1"), _raw("working", "2")))
    registry = ProviderRegistry(
        (
            ProviderRegistration(provider=failed, priority=10),
            ProviderRegistration(
                provider=successful,
                priority=20,
                max_results=1,
                country="GB",
            ),
        )
    )
    service = JobSearchService(
        registry=registry,
        normalizer=JobNormalizer(clock=lambda: _NOW),
    )

    result = await service.search(_request())

    assert len(result.jobs) == 1
    assert result.raw_jobs_received == 1
    assert result.partial_success is True
    assert tuple(outcome.status for outcome in result.provider_outcomes) == (
        ProviderSearchStatus.FAILED,
        ProviderSearchStatus.SUCCESS,
    )
    assert successful.requests[0].max_results == 1
    assert successful.requests[0].country == "GB"


@pytest.mark.asyncio
async def test_service_applies_provider_specific_user_target_before_registration_fallback() -> None:
    serpapi = _Provider("serpapi")
    himalayas = _Provider("himalayas")
    service = JobSearchService(
        registry=ProviderRegistry(
            (
                ProviderRegistration(provider=serpapi, country="US"),
                ProviderRegistration(provider=himalayas, country="GB"),
            )
        )
    )
    request = _request().model_copy(
        update={
            "provider_targets": {
                "serpapi": ProviderSearchTarget(country="NG", location="Lagos, Nigeria"),
                "himalayas": ProviderSearchTarget(country="NG"),
            }
        }
    )

    await service.search_sources(request)

    assert serpapi.requests[0].country == "NG"
    assert serpapi.requests[0].query.location == "Lagos, Nigeria"
    assert serpapi.requests[0].provider_targets == {}
    assert himalayas.requests[0].country == "NG"
    assert himalayas.requests[0].query.location is None


@pytest.mark.asyncio
async def test_service_uses_configured_location_when_user_did_not_supply_one() -> None:
    serpapi = _Provider("serpapi")
    service = JobSearchService(
        registry=ProviderRegistry(
            (
                ProviderRegistration(
                    provider=serpapi,
                    country="NG",
                    location="Nigeria",
                ),
            )
        )
    )
    request = _request().model_copy(
        update={
            "query": _request().query.model_copy(update={"location": "Resume history location"}),
        }
    )

    await service.search_sources(request)

    assert serpapi.requests[0].country == "NG"
    assert serpapi.requests[0].query.location == "Nigeria"


@pytest.mark.asyncio
async def test_service_deduplicates_across_successful_providers() -> None:
    first = _Provider("first", jobs=(_raw("first", "a"),))
    second = _Provider("second", jobs=(_raw("second", "b"),))
    service = JobSearchService(
        registry=ProviderRegistry(
            (
                ProviderRegistration(provider=first, priority=1),
                ProviderRegistration(provider=second, priority=2),
            )
        ),
        normalizer=JobNormalizer(clock=lambda: _NOW),
    )

    result = await service.search(_request())

    assert len(result.jobs) == 1
    assert result.jobs[0].source == "first"
    assert len(result.duplicates) == 1
    assert result.duplicates[0].duplicate_job.source == "second"
    assert result.partial_success is False


@pytest.mark.asyncio
async def test_service_records_invalid_listing_without_losing_valid_listings() -> None:
    provider = _Provider(
        "example",
        jobs=(
            _raw("example", "valid"),
            _raw(
                "example",
                "invalid",
                url="https://user:secret@jobs.example.com/invalid",
            ),
        ),
    )
    service = JobSearchService(
        registry=ProviderRegistry((ProviderRegistration(provider=provider),)),
        normalizer=JobNormalizer(clock=lambda: _NOW),
    )

    result = await service.search(_request())

    assert len(result.jobs) == 1
    assert result.normalization_failures[0].external_id == "invalid"


@pytest.mark.asyncio
async def test_service_raises_when_every_provider_fails() -> None:
    registry = ProviderRegistry(
        (
            ProviderRegistration(provider=_Provider("one", error=ProviderRequestError("failure"))),
            ProviderRegistration(provider=_Provider("two", error=ProviderRequestError("failure"))),
        )
    )

    with pytest.raises(AllProvidersFailedError) as captured:
        await JobSearchService(registry=registry).search(_request())

    assert captured.value.provider_names == ("one", "two")
    assert all(
        outcome.error_code == "provider_request_error"
        for outcome in captured.value.provider_outcomes
    )
