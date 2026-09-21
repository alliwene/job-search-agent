"""Tests for deterministic per-user provider geography."""

from uuid import UUID

from job_notifier.domain.jobs import (
    SearchPreferences,
    SearchQuery,
)
from job_notifier.search.targeting import resolve_provider_targets


def _query(*, location: str | None = None, remote_only: bool = False) -> SearchQuery:
    return SearchQuery(
        query_id=UUID(int=1),
        terms="Platform Engineer",
        target_title="Platform Engineer",
        location=location,
        remote_only=remote_only,
        rationale="Matches explicit preferences.",
    )


def test_targets_use_explicit_local_and_remote_preferences() -> None:
    preferences = SearchPreferences(
        preferred_locations=("Lagos, Nigeria", "Remote"),
        residence_country="NG",
        preferred_countries=("NG",),
        remote_work_countries=("NG",),
    )

    targets = resolve_provider_targets(
        preferences=preferences,
        query=_query(location="Remote", remote_only=True),
        query_index=0,
    )

    assert targets["serpapi"].country == "NG"
    assert targets["serpapi"].location == "Lagos, Nigeria"
    assert targets["jooble"].country == "NG"
    assert targets["jooble"].location == "Lagos, Nigeria"
    assert targets["himalayas"].country == "NG"


def test_targets_fall_back_to_residence_country() -> None:
    targets = resolve_provider_targets(
        preferences=SearchPreferences(residence_country="NG"),
        query=_query(),
        query_index=0,
    )

    assert targets["serpapi"].country == "NG"
    assert targets["serpapi"].location is None
    assert targets["jooble"].country == "NG"
    assert targets["jooble"].location is None
    assert targets["himalayas"].country == "NG"


def test_generated_location_is_ignored_without_an_explicit_location_preference() -> None:
    targets = resolve_provider_targets(
        preferences=SearchPreferences(residence_country="NG"),
        query=_query(location="Previous employment location"),
        query_index=0,
    )

    assert targets["serpapi"].country == "NG"
    assert targets["serpapi"].location is None
    assert targets["jooble"].country == "NG"
    assert targets["jooble"].location is None


def test_multiple_countries_are_distributed_across_bounded_queries() -> None:
    preferences = SearchPreferences(
        preferred_locations=("Lagos, Nigeria", "London, United Kingdom"),
        preferred_countries=("NG", "GB"),
        remote_work_countries=("NG", "GB"),
    )

    first = resolve_provider_targets(
        preferences=preferences,
        query=_query(),
        query_index=0,
    )
    second = resolve_provider_targets(
        preferences=preferences,
        query=_query(),
        query_index=1,
    )

    assert (first["serpapi"].country, first["serpapi"].location) == (
        "NG",
        "Lagos, Nigeria",
    )
    assert (second["serpapi"].country, second["serpapi"].location) == (
        "GB",
        "London, United Kingdom",
    )
    assert (first["jooble"].country, first["jooble"].location) == (
        "NG",
        "Lagos, Nigeria",
    )
    assert (second["jooble"].country, second["jooble"].location) == (
        "GB",
        "London, United Kingdom",
    )
    assert first["himalayas"].country == "NG"
    assert second["himalayas"].country == "GB"


def test_environment_fallbacks_remain_when_user_has_no_geography() -> None:
    targets = resolve_provider_targets(
        preferences=SearchPreferences(),
        query=_query(),
        query_index=0,
    )

    assert targets == {}


def test_matching_query_location_selects_positionally_paired_country() -> None:
    preferences = SearchPreferences(
        preferred_locations=("Lagos, Nigeria", "London, United Kingdom"),
        preferred_countries=("NG", "GB"),
    )

    targets = resolve_provider_targets(
        preferences=preferences,
        query=_query(location="London, United Kingdom"),
        query_index=0,
    )

    assert targets["serpapi"].country == "GB"
    assert targets["serpapi"].location == "London, United Kingdom"
    assert targets["jooble"].country == "GB"
    assert targets["jooble"].location == "London, United Kingdom"
