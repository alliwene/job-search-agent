"""Tests for explainable deterministic filtering before semantic scoring."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from job_notifier.domain.enums import (
    EmploymentType,
    LocationPolicy,
    RemoteEligibilityScope,
    VisaSponsorship,
    WorkArrangement,
)
from job_notifier.domain.jobs import (
    JobPosting,
    SearchPreferences,
)
from job_notifier.scoring.exceptions import ScoringConfigurationError
from job_notifier.scoring.filtering import FilterReason, HardFilter

_NOW = datetime(2026, 8, 29, 9, 0, tzinfo=UTC)


def _job(**updates: object) -> JobPosting:
    values: dict[str, object] = {
        "id": UUID(int=1),
        "external_id": "job-1",
        "external_id_is_stable": True,
        "source": "example",
        "company_name": "Good Corp",
        "title": "Senior Platform Engineer",
        "country": "GB",
        "location": "Remote, United Kingdom",
        "remote_type": WorkArrangement.REMOTE,
        "description": "Build Python and Kubernetes services. Security clearance required.",
        "salary_min": 120_000,
        "salary_max": 150_000,
        "salary_currency": "GBP",
        "posted_at": _NOW - timedelta(days=2),
        "discovered_at": _NOW,
        "canonical_url": "https://jobs.example.test/1",
        "employment_type": EmploymentType.FULL_TIME,
        "content_hash": "a" * 64,
        "canonical_key": "job-1",
    }
    values.update(updates)
    return JobPosting.model_validate(values)


def test_hard_filter_returns_every_applicable_reason_in_policy_order() -> None:
    job = _job(
        company_name="Blocked Corp",
        title="Legacy Intern Engineer",
        country="US",
        remote_type=WorkArrangement.ONSITE,
        description="Maintain forbidden legacy systems.",
        employment_type=EmploymentType.INTERNSHIP,
        salary_min=40_000,
        salary_max=60_000,
        salary_currency="USD",
        posted_at=_NOW - timedelta(days=10),
    )
    preferences = SearchPreferences(
        excluded_countries=("us",),
        excluded_companies=("blocked corp",),
        excluded_titles=("Intern",),
        excluded_keywords=("forbidden",),
        employment_types=(EmploymentType.FULL_TIME,),
        minimum_salary=100_000,
        salary_currency="USD",
        remote_preferences=(WorkArrangement.REMOTE,),
        required_skills=("Python",),
        required_keywords=("security clearance",),
        max_job_age_days=7,
    )

    result = HardFilter(clock=lambda: _NOW).evaluate(job, preferences)

    assert result.accepted is False
    assert result.reasons == (
        FilterReason.JOB_TOO_OLD.value,
        FilterReason.COUNTRY_EXCLUDED.value,
        FilterReason.COMPANY_EXCLUDED.value,
        FilterReason.TITLE_EXCLUDED.value,
        FilterReason.KEYWORD_EXCLUDED.value,
        FilterReason.EMPLOYMENT_TYPE_NOT_ALLOWED.value,
        FilterReason.SALARY_BELOW_MINIMUM.value,
        FilterReason.WORK_ARRANGEMENT_NOT_ALLOWED.value,
        FilterReason.REQUIRED_SKILL_MISSING.value,
        FilterReason.REQUIRED_KEYWORD_MISSING.value,
    )


def test_hard_filter_accepts_complete_match() -> None:
    preferences = SearchPreferences(
        excluded_countries=("US",),
        employment_types=(EmploymentType.FULL_TIME,),
        minimum_salary=100_000,
        salary_currency="GBP",
        remote_preferences=(WorkArrangement.REMOTE,),
        required_skills=("Python", "Kubernetes"),
        required_keywords=("security clearance",),
    )

    result = HardFilter(clock=lambda: _NOW).evaluate(_job(), preferences)

    assert result.accepted is True
    assert result.reasons == ()


def test_unknown_values_do_not_trigger_rules_that_require_definite_evidence() -> None:
    job = _job(
        posted_at=None,
        country=None,
        employment_type=None,
        salary_min=50_000,
        salary_max=None,
        salary_currency="EUR",
    )
    preferences = SearchPreferences(
        excluded_countries=("US",),
        employment_types=(EmploymentType.FULL_TIME,),
        minimum_salary=100_000,
        salary_currency="GBP",
    )

    assert HardFilter(clock=lambda: _NOW).evaluate(job, preferences).accepted is True


def test_remote_country_restriction_rejects_worker_based_in_nigeria() -> None:
    job = _job(
        remote_eligibility_scope=RemoteEligibilityScope.RESTRICTED,
        remote_eligible_countries=("US", "CA"),
    )
    preferences = SearchPreferences(
        residence_country="NG",
        remote_work_countries=("NG",),
    )

    result = HardFilter(clock=lambda: _NOW).evaluate(job, preferences)

    assert result.reasons == (FilterReason.REMOTE_LOCATION_INELIGIBLE.value,)


def test_worldwide_remote_job_accepts_worker_based_in_nigeria() -> None:
    job = _job(remote_eligibility_scope=RemoteEligibilityScope.WORLDWIDE)
    preferences = SearchPreferences(
        residence_country="NG",
        remote_work_countries=("NG",),
    )

    assert HardFilter(clock=lambda: _NOW).evaluate(job, preferences).accepted is True


def test_required_location_relocation_and_sponsorship_use_only_explicit_evidence() -> None:
    job = _job(
        country="US",
        remote_type=WorkArrangement.ONSITE,
        visa_sponsorship=VisaSponsorship.UNAVAILABLE,
    )
    preferences = SearchPreferences(
        residence_country="NG",
        preferred_countries=("NG",),
        work_authorization_countries=("NG",),
        requires_visa_sponsorship=True,
        willing_to_relocate=False,
        location_policy=LocationPolicy.REQUIRE,
    )

    result = HardFilter(clock=lambda: _NOW).evaluate(job, preferences)

    assert result.reasons == (
        FilterReason.PREFERRED_COUNTRY_REQUIRED.value,
        FilterReason.RELOCATION_NOT_ALLOWED.value,
        FilterReason.VISA_SPONSORSHIP_UNAVAILABLE.value,
        FilterReason.WORK_AUTHORIZATION_UNAVAILABLE.value,
    )


def test_job_at_exact_age_boundary_is_accepted() -> None:
    job = _job(posted_at=_NOW - timedelta(days=7))

    result = HardFilter(clock=lambda: _NOW).evaluate(
        job,
        SearchPreferences(max_job_age_days=7),
    )

    assert result.accepted is True


def test_phrase_matching_does_not_match_required_go_inside_another_word() -> None:
    job = _job(description="Maintain an ongoing Python service.")

    result = HardFilter(clock=lambda: _NOW).evaluate(
        job,
        SearchPreferences(required_skills=("Go",)),
    )

    assert result.reasons == (FilterReason.REQUIRED_SKILL_MISSING.value,)


def test_hard_filter_rejects_naive_clock() -> None:
    hard_filter = HardFilter(clock=lambda: datetime(2026, 8, 29, 9, 0))

    with pytest.raises(ScoringConfigurationError, match="aware"):
        hard_filter.evaluate(_job(), SearchPreferences())
