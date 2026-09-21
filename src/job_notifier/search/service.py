"""Failure-isolated provider search orchestration."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from time import monotonic

from job_notifier.domain.jobs import (
    JobPosting,
    JobSearchRequest,
    ProviderSearchTarget,
    RawJob,
)
from job_notifier.search.deduplication import JobDeduplicator
from job_notifier.search.exceptions import (
    AllProvidersFailedError,
    JobNormalizationError,
    ProviderConfigurationError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTimeoutError,
)
from job_notifier.search.models import (
    DeduplicationResult,
    JobSearchResult,
    NormalizationFailure,
    NormalizedJobsResult,
    ProviderSearchOutcome,
    ProviderSearchStatus,
    RawSearchResult,
)
from job_notifier.search.normalization import JobNormalizer
from job_notifier.search.registry import ProviderRegistration, ProviderRegistry

MonotonicClock = Callable[[], float]


@dataclass(frozen=True, slots=True)
class _ProviderInvocation:
    outcome: ProviderSearchOutcome
    jobs: tuple[RawJob, ...]


class _RateGate:
    def __init__(self, *, clock: MonotonicClock = monotonic) -> None:
        self._clock = clock
        self._lock = asyncio.Lock()
        self._last_started_at: float | None = None

    async def wait(self, minimum_interval_seconds: float) -> None:
        async with self._lock:
            now = self._clock()
            if self._last_started_at is not None:
                remaining = minimum_interval_seconds - (now - self._last_started_at)
                if remaining > 0:
                    await asyncio.sleep(remaining)
            self._last_started_at = self._clock()


class JobSearchService:
    """Search enabled providers, normalize listings, and deduplicate successful results."""

    def __init__(
        self,
        *,
        registry: ProviderRegistry,
        normalizer: JobNormalizer | None = None,
        deduplicator: JobDeduplicator | None = None,
        monotonic_clock: MonotonicClock = monotonic,
    ) -> None:
        self._registry = registry
        self._normalizer = normalizer or JobNormalizer()
        self._deduplicator = deduplicator or JobDeduplicator()
        self._monotonic_clock = monotonic_clock
        self._rate_gates: dict[str, _RateGate] = {}

    async def search(
        self,
        request: JobSearchRequest,
        *,
        historical_jobs: Sequence[JobPosting] = (),
    ) -> JobSearchResult:
        """Return canonical unique jobs while isolating individual provider failures."""
        raw_result = await self.search_sources(request)
        normalized_result = self.normalize_jobs(raw_result.jobs)
        deduplicated = self.deduplicate_jobs(
            normalized_result.jobs,
            historical_jobs=historical_jobs,
        )
        return JobSearchResult(
            jobs=deduplicated.jobs,
            duplicates=deduplicated.duplicates,
            provider_outcomes=raw_result.provider_outcomes,
            normalization_failures=normalized_result.failures,
            raw_jobs_received=raw_result.raw_jobs_received,
        )

    async def search_sources(self, request: JobSearchRequest) -> RawSearchResult:
        """Search enabled providers while preserving each isolated provider outcome."""
        registrations = self._registry.enabled()
        if not registrations:
            raise ProviderConfigurationError("no job-search provider is enabled")

        invocations = await asyncio.gather(
            *(self._invoke_provider(registration, request) for registration in registrations)
        )
        successful = tuple(
            invocation
            for invocation in invocations
            if invocation.outcome.status is ProviderSearchStatus.SUCCESS
        )
        if not successful:
            raise AllProvidersFailedError(tuple(invocation.outcome for invocation in invocations))

        return RawSearchResult(
            jobs=tuple(job for invocation in successful for job in invocation.jobs),
            provider_outcomes=tuple(invocation.outcome for invocation in invocations),
        )

    def normalize_jobs(self, raw_jobs: Sequence[RawJob]) -> NormalizedJobsResult:
        """Normalize provider listings while isolating unusable individual listings."""
        normalized_jobs: list[JobPosting] = []
        normalization_failures: list[NormalizationFailure] = []
        for raw_job in raw_jobs:
            try:
                normalized_jobs.append(self._normalizer.normalize(raw_job))
            except JobNormalizationError:
                normalization_failures.append(
                    NormalizationFailure(
                        provider=raw_job.provider,
                        external_id=raw_job.external_id,
                        error_code="job_normalization_error",
                    )
                )
        return NormalizedJobsResult(
            jobs=tuple(normalized_jobs),
            failures=tuple(normalization_failures),
        )

    def deduplicate_jobs(
        self,
        jobs: Sequence[JobPosting],
        *,
        historical_jobs: Sequence[JobPosting] = (),
    ) -> DeduplicationResult:
        """Deduplicate canonical listings within the run and against history."""
        return self._deduplicator.deduplicate(
            jobs,
            historical_jobs=historical_jobs,
        )

    async def _invoke_provider(
        self,
        registration: ProviderRegistration,
        request: JobSearchRequest,
    ) -> _ProviderInvocation:
        provider = registration.provider
        started_at = self._monotonic_clock()
        target = request.provider_targets.get(provider.name)
        effective_query = request.query
        effective_location = _effective_location(target=target, registration=registration)
        if effective_location is not None:
            effective_query = effective_query.model_copy(update={"location": effective_location})
        effective_request = request.model_copy(
            update={
                "country": (
                    target.country
                    if target is not None and target.country is not None
                    else request.country or registration.country
                ),
                "query": effective_query,
                "max_results": min(request.max_results, registration.max_results),
                "provider_targets": {},
            }
        )
        try:
            gate = self._rate_gates.setdefault(
                provider.name,
                _RateGate(clock=self._monotonic_clock),
            )
            await gate.wait(registration.minimum_interval_seconds)
            async with asyncio.timeout(registration.timeout_seconds):
                results = tuple(await provider.search(effective_request))
            if len(results) > effective_request.max_results:
                results = results[: effective_request.max_results]
            if any(result.provider != provider.name for result in results):
                raise ProviderResponseError("provider returned a mismatched provider identifier")
        except TimeoutError:
            return self._failed_invocation(provider.name, started_at, "timeout")
        except ProviderTimeoutError:
            return self._failed_invocation(provider.name, started_at, "timeout")
        except ProviderRequestError:
            return self._failed_invocation(provider.name, started_at, "provider_request_error")
        except ProviderResponseError:
            return self._failed_invocation(provider.name, started_at, "provider_response_error")
        except Exception:
            return self._failed_invocation(provider.name, started_at, "unexpected_provider_error")

        return _ProviderInvocation(
            outcome=ProviderSearchOutcome(
                provider=provider.name,
                status=ProviderSearchStatus.SUCCESS,
                jobs_received=len(results),
                duration_ms=self._duration_ms(started_at),
            ),
            jobs=results,
        )

    def _failed_invocation(
        self,
        provider: str,
        started_at: float,
        error_code: str,
    ) -> _ProviderInvocation:
        return _ProviderInvocation(
            outcome=ProviderSearchOutcome(
                provider=provider,
                status=ProviderSearchStatus.FAILED,
                jobs_received=0,
                duration_ms=self._duration_ms(started_at),
                error_code=error_code,
            ),
            jobs=(),
        )

    def _duration_ms(self, started_at: float) -> int:
        return max(0, round((self._monotonic_clock() - started_at) * 1_000))


def _effective_location(
    *,
    target: ProviderSearchTarget | None,
    registration: ProviderRegistration,
) -> str | None:
    if target is None:
        return registration.location
    if target.location is not None:
        return target.location
    if registration.location is None:
        return None
    if target.country == registration.country:
        return registration.location
    return target.country or registration.location
