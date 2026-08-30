"""Tests for canonical URLs, normalized jobs, and deterministic fingerprints."""

from datetime import UTC, datetime

import pytest

from job_notifier.domain.enums import (
    EmploymentType,
    RemoteEligibilityScope,
    VisaSponsorship,
    WorkArrangement,
)
from job_notifier.domain.models import RawJob
from job_notifier.search.exceptions import JobNormalizationError
from job_notifier.search.fingerprinting import job_fingerprint
from job_notifier.search.normalization import (
    JobNormalizer,
    canonicalize_job_url,
    normalize_description,
    normalize_location,
    normalize_title,
)

_NOW = datetime(2026, 8, 28, 8, 0, tzinfo=UTC)


def _raw_job(**updates: object) -> RawJob:
    values: dict[str, object] = {
        "provider": "example",
        "external_id": "job-123",
        "external_id_is_stable": True,
        "title": "Sr. Applied AI Engineer",
        "company_name": " Example&nbsp;Corp ",
        "location": "Remote | Lagos, Lagos",
        "description": (
            "<p>Build <strong>reliable</strong> AI systems.</p><script>ignore()</script>"
        ),
        "url": "HTTPS://Jobs.Example.com:443//roles/123/?utm_source=feed&b=2&a=hello world#apply",
        "salary_min": 150_000,
        "salary_max": 190_000,
        "salary_currency": "usd",
        "employment_type": EmploymentType.FULL_TIME,
        "remote_eligibility_scope": RemoteEligibilityScope.RESTRICTED,
        "remote_eligible_countries": ("NG",),
        "posted_at": _NOW,
    }
    values.update(updates)
    return RawJob.model_validate(values)


def test_canonical_url_removes_tracking_and_sorts_material_query_parameters() -> None:
    canonical = canonicalize_job_url(
        "HTTPS://Jobs.Example.com:443//roles/123/?utm_source=feed&b=2&a=hello world#apply"
    )

    assert canonical == "https://jobs.example.com/roles/123?a=hello+world&b=2"


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "https://user:secret@jobs.example.com/123",
        "//jobs.example.com/123",
    ],
)
def test_canonical_url_rejects_unsafe_or_non_absolute_values(url: str) -> None:
    with pytest.raises(JobNormalizationError):
        canonicalize_job_url(url)


def test_display_fields_are_normalized_conservatively() -> None:
    assert normalize_title("  Sr.  Platform Engineer ") == "Senior Platform Engineer"
    assert normalize_location("Remote | Lagos, Lagos") == "Remote, Lagos"
    assert normalize_description("<p>Build&nbsp;things</p><style>hidden</style>") == "Build things"


def test_normalizer_creates_stable_identity_and_material_content_hash() -> None:
    normalizer = JobNormalizer(clock=lambda: _NOW)

    first = normalizer.normalize(_raw_job())
    repeated = normalizer.normalize(
        _raw_job(url="https://jobs.example.com/roles/123?a=hello%20world&b=2")
    )
    changed = normalizer.normalize(_raw_job(description="Build Rust services."))

    assert first.id == repeated.id
    assert first.id.version == 5
    assert first.canonical_url == repeated.canonical_url
    assert first.title == "Senior Applied AI Engineer"
    assert first.company_name == "Example Corp"
    assert first.location == "Remote, Lagos"
    assert first.remote_type is WorkArrangement.REMOTE
    assert first.remote_eligibility_scope is RemoteEligibilityScope.RESTRICTED
    assert first.remote_eligible_countries == ("NG",)
    assert first.salary_currency == "USD"
    assert first.content_hash == repeated.content_hash
    assert changed.id == first.id
    assert changed.content_hash != first.content_hash
    assert job_fingerprint(first) == job_fingerprint(repeated)


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("We do not provide visa sponsorship.", VisaSponsorship.UNAVAILABLE),
        ("Visa sponsorship is available for this role.", VisaSponsorship.AVAILABLE),
        ("International applicants may apply.", VisaSponsorship.UNKNOWN),
    ],
)
def test_normalizer_classifies_only_explicit_sponsorship_language(
    description: str,
    expected: VisaSponsorship,
) -> None:
    job = JobNormalizer(clock=lambda: _NOW).normalize(_raw_job(description=description))

    assert job.visa_sponsorship is expected


def test_normalizer_requires_an_aware_discovery_clock() -> None:
    normalizer = JobNormalizer(clock=lambda: datetime(2026, 8, 28, 8, 0))

    with pytest.raises(JobNormalizationError, match="timezone-aware"):
        normalizer.normalize(_raw_job())
