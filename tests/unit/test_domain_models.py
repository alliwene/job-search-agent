"""Validation tests for infrastructure-independent business models."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from job_notifier.domain.enums import (
    JobRecommendation,
    LocationPolicy,
    NotificationStatus,
    RemoteEligibilityScope,
    SearchRunStatus,
    TriggerType,
)
from job_notifier.domain.jobs import (
    JobPosting,
    RawJob,
    SearchPreferences,
)
from job_notifier.domain.notifications import Notification
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.schedules import JobSearchSchedule
from job_notifier.domain.scoring import FilterResult, JobMatchScore


def test_candidate_profile_is_immutable_and_deduplicates_text() -> None:
    profile = CandidateProfile(
        profile_id=uuid4(),
        user_id=uuid4(),
        version=1,
        skills=("Python", "python", "PostgreSQL"),
    )

    assert profile.skills == ("Python", "PostgreSQL")
    with pytest.raises(ValidationError, match="frozen"):
        profile.__setattr__("version", 2)


def test_search_preferences_require_currency_for_salary() -> None:
    with pytest.raises(ValidationError, match="salary_currency"):
        SearchPreferences(minimum_salary=100_000)

    preferences = SearchPreferences(minimum_salary=100_000, salary_currency="usd")

    assert preferences.salary_currency == "USD"


def test_search_preferences_validate_and_normalize_notification_email() -> None:
    preferences = SearchPreferences(notification_email="Alli+jobs@Example.COM")

    assert preferences.notification_email == "Alli+jobs@example.com"
    assert SearchPreferences(notification_email="   ").notification_email is None
    with pytest.raises(ValidationError, match="notification_email"):
        SearchPreferences(notification_email="not-an-email")


def test_search_preferences_normalize_explicit_geographic_eligibility() -> None:
    preferences = SearchPreferences(
        residence_country="ng",
        preferred_countries=("ng", "ZA", "NG"),
        work_authorization_countries=("ng",),
        remote_work_countries=("ng",),
        requires_visa_sponsorship=True,
        willing_to_relocate=True,
        location_policy=LocationPolicy.REQUIRE,
    )

    assert preferences.residence_country == "NG"
    assert preferences.preferred_countries == ("NG", "ZA")
    assert preferences.work_authorization_countries == ("NG",)
    assert preferences.remote_work_countries == ("NG",)

    with pytest.raises(ValidationError, match=r"at most 2|two-letter"):
        SearchPreferences(residence_country="Nigeria")


def test_remote_eligibility_requires_countries_only_for_restricted_scope() -> None:
    values: dict[str, object] = {
        "provider": "example",
        "title": "Engineer",
        "company_name": "Example",
        "description": "Build systems",
        "url": "https://example.test/job",
    }
    with pytest.raises(ValidationError, match="at least one country"):
        RawJob.model_validate(
            {
                **values,
                "remote_eligibility_scope": RemoteEligibilityScope.RESTRICTED,
            }
        )

    with pytest.raises(ValidationError, match="require restricted"):
        RawJob.model_validate({**values, "remote_eligible_countries": ("NG",)})


def test_job_posting_validates_url_salary_and_timezone() -> None:
    values = {
        "id": uuid4(),
        "source": "example",
        "company_name": "Example Corp",
        "title": "Applied AI Engineer",
        "description": "Build reliable AI systems.",
        "salary_min": 180_000,
        "salary_max": 160_000,
        "salary_currency": "USD",
        "discovered_at": datetime.now(UTC),
        "canonical_url": "https://jobs.example.test/123",
        "content_hash": "a" * 64,
        "canonical_key": "example-corp|applied-ai-engineer|123",
    }

    with pytest.raises(ValidationError, match="salary_max"):
        JobPosting.model_validate(values)

    values["salary_max"] = 200_000
    values["canonical_url"] = "/jobs/123"
    with pytest.raises(ValidationError, match="absolute HTTP"):
        JobPosting.model_validate(values)

    values["canonical_url"] = "https://jobs.example.test/123"
    values["discovered_at"] = datetime.now()
    with pytest.raises(ValidationError, match="timezone"):
        JobPosting.model_validate(values)


def test_filter_rejection_is_explainable() -> None:
    with pytest.raises(ValidationError, match="reason"):
        FilterResult(accepted=False)

    assert FilterResult(accepted=False, reasons=("excluded_company",)).reasons

    with pytest.raises(ValidationError, match="accepted job"):
        FilterResult(accepted=True, reasons=("excluded_company",))


def test_match_score_equals_component_total() -> None:
    values = {
        "total_score": 89,
        "skills_score": 27,
        "experience_score": 18,
        "title_score": 14,
        "seniority_score": 8,
        "industry_score": 8,
        "location_score": 5,
        "compensation_score": 4,
        "trajectory_score": 5,
        "recommendation": JobRecommendation.STRONG_APPLY,
        "explanation": "Strong alignment.",
        "model_name": "fake-model",
        "prompt_version": "score-job-v1",
        "scoring_policy_version": "scoring-v1",
    }
    score = JobMatchScore.model_validate(values)
    assert score.total_score == 89

    values["total_score"] = 90
    with pytest.raises(ValidationError, match="sum"):
        JobMatchScore.model_validate(values)


def test_schedule_requires_iana_timezone() -> None:
    values = {
        "id": uuid4(),
        "user_id": uuid4(),
        "profile_id": uuid4(),
        "timezone": "Africa/Lagos",
        "local_cron_expression": "0 7 * * 1",
    }
    assert JobSearchSchedule.model_validate(values).timezone == "Africa/Lagos"

    values["timezone"] = "UTC+1"
    with pytest.raises(ValidationError, match="IANA"):
        JobSearchSchedule.model_validate(values)


def test_terminal_search_run_requires_completion_time() -> None:
    with pytest.raises(ValidationError, match="completed_at"):
        SearchRun(
            id=uuid4(),
            user_id=uuid4(),
            profile_id=uuid4(),
            profile_version=1,
            trigger_type=TriggerType.MANUAL,
            started_at=datetime.now(UTC),
            status=SearchRunStatus.SUCCESS,
            graph_version="graph-v1",
            configuration_version="foundation-v1",
        )


def test_notification_delivery_metadata_matches_status() -> None:
    values = {
        "id": uuid4(),
        "user_id": uuid4(),
        "search_run_id": uuid4(),
        "channel": "email",
        "destination": "user@example.test",
        "subject": "Matches",
        "body": "One match.",
        "idempotency_key": "stable-key",
        "status": NotificationStatus.SENT,
    }

    with pytest.raises(ValidationError, match="provider_message_id"):
        Notification.model_validate(values)

    values["provider_message_id"] = "provider-1"
    assert Notification.model_validate(values).status is NotificationStatus.SENT
