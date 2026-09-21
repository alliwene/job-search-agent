"""Tests for deterministic provider registration and runtime policy."""

from collections.abc import Sequence

import pytest

from job_notifier.domain.jobs import (
    JobSearchRequest,
    RawJob,
)
from job_notifier.search.exceptions import ProviderRegistryError
from job_notifier.search.registry import ProviderRegistration, ProviderRegistry


class _Provider:
    def __init__(self, name: str) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    async def search(self, request: JobSearchRequest) -> Sequence[RawJob]:
        del request
        return ()


def test_registry_returns_only_enabled_providers_in_stable_priority_order() -> None:
    registry = ProviderRegistry(
        (
            ProviderRegistration(provider=_Provider("zeta"), priority=20),
            ProviderRegistration(provider=_Provider("disabled"), enabled=False, priority=1),
            ProviderRegistration(provider=_Provider("alpha"), priority=20),
            ProviderRegistration(provider=_Provider("first"), priority=10),
        )
    )

    assert tuple(item.provider.name for item in registry.enabled()) == (
        "first",
        "alpha",
        "zeta",
    )
    assert registry.get("ALPHA") is not None


def test_registry_rejects_duplicate_or_invalid_provider_policies() -> None:
    provider = _Provider("example")
    registry = ProviderRegistry((ProviderRegistration(provider=provider),))

    with pytest.raises(ProviderRegistryError, match="already registered"):
        registry.register(ProviderRegistration(provider=provider))

    with pytest.raises(ProviderRegistryError, match="lowercase"):
        ProviderRegistration(provider=_Provider("Example"))

    with pytest.raises(ProviderRegistryError, match="two-letter"):
        ProviderRegistration(provider=_Provider("example"), country="england")

    with pytest.raises(ProviderRegistryError, match="location"):
        ProviderRegistration(provider=_Provider("other"), location=" ")
