"""Shared validation primitives for immutable domain values."""

from datetime import datetime
from typing import TypeVar

from pydantic import BaseModel, ConfigDict

from job_notifier.domain.enums import RemoteEligibilityScope

_DomainModelT = TypeVar("_DomainModelT", bound="DomainModel")


def unique_text(values: tuple[str, ...]) -> tuple[str, ...]:
    """Remove case-insensitive duplicates while preserving user order."""
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return tuple(result)


def normalize_country_codes(values: tuple[str, ...]) -> tuple[str, ...]:
    countries = tuple(country.upper() for country in values)
    if any(len(country) != 2 or not country.isalpha() for country in countries):
        raise ValueError("countries must contain two-letter country codes")
    return unique_text(countries)


def validate_remote_eligibility(
    *,
    scope: RemoteEligibilityScope,
    countries: tuple[str, ...],
) -> None:
    if scope is RemoteEligibilityScope.RESTRICTED and not countries:
        raise ValueError("restricted remote eligibility requires at least one country")
    if scope is not RemoteEligibilityScope.RESTRICTED and countries:
        raise ValueError("remote eligible countries require restricted remote eligibility")


def require_aware(value: datetime | None, field_name: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError(f"{field_name} must include a timezone")
    return value


class DomainModel(BaseModel):
    """Base configuration for immutable domain values."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
