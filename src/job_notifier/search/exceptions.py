"""Expected failures at job-search boundaries."""

from typing import TYPE_CHECKING

from job_notifier.exceptions import JobNotifierError

if TYPE_CHECKING:
    from job_notifier.search.models import ProviderSearchOutcome


class JobSearchError(JobNotifierError):
    """Base class for search orchestration failures."""


class ProviderConfigurationError(JobSearchError):
    """Raised when a provider cannot be safely constructed or selected."""


class ProviderRegistryError(JobSearchError):
    """Raised when provider registration violates registry invariants."""


class ProviderRequestError(JobSearchError):
    """Raised when a provider request cannot complete successfully."""


class ProviderTimeoutError(ProviderRequestError):
    """Raised when a provider exceeds an explicit request deadline."""


class ProviderResponseError(JobSearchError):
    """Raised when a provider returns an unusable response."""


class JobNormalizationError(JobSearchError):
    """Raised when a raw provider result cannot become a canonical job."""


class AllProvidersFailedError(JobSearchError):
    """Raised when no enabled provider completes successfully."""

    def __init__(self, provider_outcomes: tuple["ProviderSearchOutcome", ...]) -> None:
        self.provider_outcomes = provider_outcomes
        self.provider_names = tuple(outcome.provider for outcome in provider_outcomes)
        super().__init__(
            f"all enabled job-search providers failed: {', '.join(self.provider_names)}"
        )
