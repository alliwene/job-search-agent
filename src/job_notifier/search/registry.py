"""Deterministic registry and contract for configured job-search providers."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from job_notifier.domain.jobs import (
    JobSearchRequest,
    RawJob,
)
from job_notifier.search.exceptions import ProviderRegistryError


class JobSearchProvider(Protocol):
    """Provider-neutral asynchronous job-search boundary."""

    @property
    def name(self) -> str: ...

    async def search(self, request: JobSearchRequest) -> Sequence[RawJob]: ...


@dataclass(frozen=True, slots=True)
class ProviderRegistration:
    """One provider plus its runtime policy."""

    provider: JobSearchProvider
    enabled: bool = True
    priority: int = 100
    timeout_seconds: float = 30.0
    max_results: int = 50
    country: str | None = None
    location: str | None = None
    minimum_interval_seconds: float = 0.0

    def __post_init__(self) -> None:
        name = self.provider.name.strip()
        if not name or name != name.casefold():
            raise ProviderRegistryError("provider names must be non-empty lowercase identifiers")
        if self.timeout_seconds <= 0:
            raise ProviderRegistryError("provider timeout must be positive")
        if not 1 <= self.max_results <= 500:
            raise ProviderRegistryError("provider max_results must be between 1 and 500")
        if self.minimum_interval_seconds < 0:
            raise ProviderRegistryError("provider minimum interval cannot be negative")
        if self.country is not None:
            country = self.country.strip().upper()
            if len(country) != 2 or not country.isalpha():
                raise ProviderRegistryError("provider country must be a two-letter code")
            object.__setattr__(self, "country", country)
        if self.location is not None:
            location = self.location.strip()
            if not location or len(location) > 500:
                raise ProviderRegistryError("provider location must contain 1 to 500 characters")
            object.__setattr__(self, "location", location)


class ProviderRegistry:
    """Own unique providers and expose enabled entries in stable priority order."""

    def __init__(self, registrations: tuple[ProviderRegistration, ...] = ()) -> None:
        self._registrations: dict[str, ProviderRegistration] = {}
        for registration in registrations:
            self.register(registration)

    def register(self, registration: ProviderRegistration) -> None:
        """Add one provider, rejecting ambiguous duplicate names."""
        name = registration.provider.name
        if name in self._registrations:
            raise ProviderRegistryError(f"provider is already registered: {name}")
        self._registrations[name] = registration

    def get(self, name: str) -> ProviderRegistration | None:
        """Return a registration by its stable provider name."""
        return self._registrations.get(name.casefold())

    def enabled(self) -> tuple[ProviderRegistration, ...]:
        """Return enabled providers ordered by priority and stable name."""
        return tuple(
            sorted(
                (
                    registration
                    for registration in self._registrations.values()
                    if registration.enabled
                ),
                key=lambda registration: (
                    registration.priority,
                    registration.provider.name,
                ),
            )
        )

    def all(self) -> tuple[ProviderRegistration, ...]:
        """Return every provider registration in stable name order."""
        return tuple(self._registrations[name] for name in sorted(self._registrations))
