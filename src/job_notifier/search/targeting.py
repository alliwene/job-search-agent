"""Deterministic per-user provider geography derived from explicit preferences."""

from job_notifier.domain.models import (
    ProviderSearchTarget,
    SearchPreferences,
    SearchQuery,
)

_SERPAPI_PROVIDER = "serpapi"
_JOOBLE_PROVIDER = "jooble"
_HIMALAYAS_PROVIDER = "himalayas"
_GENERIC_REMOTE_LOCATIONS = frozenset({"remote", "worldwide", "anywhere"})


def resolve_provider_targets(
    *,
    preferences: SearchPreferences,
    query: SearchQuery,
    query_index: int,
) -> dict[str, ProviderSearchTarget]:
    """Resolve one bounded provider target per query, preserving environment fallbacks."""
    if query_index < 0:
        raise ValueError("query_index cannot be negative")

    targets: dict[str, ProviderSearchTarget] = {}
    local_countries = preferences.preferred_countries or _optional_country(
        preferences.residence_country
    )
    if local_countries:
        country_index = query_index % len(local_countries)
        location, matched_location_index = _preferred_location(
            preferences=preferences,
            query=query,
            query_index=query_index,
        )
        if matched_location_index is not None and len(preferences.preferred_locations) == len(
            local_countries
        ):
            country_index = matched_location_index
        country = local_countries[country_index]
        targets[_SERPAPI_PROVIDER] = ProviderSearchTarget(
            country=country,
            location=location,
        )
        targets[_JOOBLE_PROVIDER] = ProviderSearchTarget(
            country=country,
            location=location,
        )

    remote_countries = preferences.remote_work_countries or _optional_country(
        preferences.residence_country
    )
    if remote_countries:
        targets[_HIMALAYAS_PROVIDER] = ProviderSearchTarget(
            country=remote_countries[query_index % len(remote_countries)]
        )

    return targets


def _preferred_location(
    *,
    preferences: SearchPreferences,
    query: SearchQuery,
    query_index: int,
) -> tuple[str | None, int | None]:
    explicit_locations = preferences.preferred_locations
    query_location = query.location
    if query_location and query_location.casefold() not in _GENERIC_REMOTE_LOCATIONS:
        for index, location in enumerate(explicit_locations):
            if query_location.casefold() == location.casefold():
                return location, index

    eligible_locations = tuple(
        (index, location)
        for index, location in enumerate(explicit_locations)
        if location.casefold() not in _GENERIC_REMOTE_LOCATIONS
    )
    if eligible_locations:
        index, location = eligible_locations[query_index % len(eligible_locations)]
        return location, index
    return None, None


def _optional_country(country: str | None) -> tuple[str, ...]:
    return (country,) if country is not None else ()


__all__ = ["resolve_provider_targets"]
