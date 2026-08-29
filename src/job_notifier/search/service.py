"""Failure-isolated provider search orchestration."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from time import monotonic

from job_notifier.domain.models import JobPosting, JobSearchRequest, RawJob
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
    JobSearchResult,
    NormalizationFailure,
    ProviderSearchOutcome,
    ProviderSearchStatus,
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

        normalized_jobs: list[JobPosting] = []
        normalization_failures: list[NormalizationFailure] = []
        for invocation in successful:
            for raw_job in invocation.jobs:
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

        deduplicated = self._deduplicator.deduplicate(
            normalized_jobs,
            historical_jobs=historical_jobs,
        )
        return JobSearchResult(
            jobs=deduplicated.jobs,
            duplicates=deduplicated.duplicates,
            provider_outcomes=tuple(invocation.outcome for invocation in invocations),
            normalization_failures=tuple(normalization_failures),
            raw_jobs_received=sum(invocation.outcome.jobs_received for invocation in invocations),
        )

    async def _invoke_provider(
        self,
        registration: ProviderRegistration,
        request: JobSearchRequest,
    ) -> _ProviderInvocation:
        provider = registration.provider
        started_at = self._monotonic_clock()
        effective_request = request.model_copy(
            update={
                "country": request.country or registration.country,
                "max_results": min(request.max_results, registration.max_results),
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
