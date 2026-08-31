"""Tests for within-run and historical same-job detection."""

from datetime import UTC, datetime, timedelta

from job_notifier.domain.models import RawJob
from job_notifier.search.deduplication import JobDeduplicator
from job_notifier.search.models import DuplicateReason
from job_notifier.search.normalization import JobNormalizer

_NOW = datetime(2026, 8, 28, 8, 0, tzinfo=UTC)


def _job(
    *,
    provider: str,
    external_id: str | None,
    url: str,
    description: str = "Build reliable AI systems.",
    discovered_at: datetime = _NOW,
    company_name: str = "Example Corp",
    external_id_is_stable: bool = True,
):
    return JobNormalizer(clock=lambda: discovered_at).normalize(
        RawJob(
            provider=provider,
            external_id=external_id,
            external_id_is_stable=external_id is not None and external_id_is_stable,
            title="Applied AI Engineer",
            company_name=company_name,
            location="Lagos",
            description=description,
            url=url,
        )
    )


def test_same_provider_external_id_wins_over_changed_content() -> None:
    first = _job(provider="adzuna", external_id="123", url="https://a.example/123")
    changed = _job(
        provider="adzuna",
        external_id="123",
        url="https://a.example/new-123",
        description="Updated responsibilities.",
    )

    result = JobDeduplicator().deduplicate((first, changed))

    assert result.jobs == (first,)
    assert result.duplicates[0].occurrence_index == 1
    assert result.duplicates[0].reason is DuplicateReason.PROVIDER_EXTERNAL_ID
    assert result.duplicates[0].matched_historical is False


def test_tracking_variants_match_by_canonical_url() -> None:
    first = _job(
        provider="source-a",
        external_id=None,
        url="https://jobs.example.com/123?utm_source=a",
    )
    repeated = _job(
        provider="source-b",
        external_id=None,
        url="https://jobs.example.com/123?utm_source=b",
        discovered_at=_NOW + timedelta(minutes=1),
    )

    result = JobDeduplicator().deduplicate((first, repeated))

    assert result.jobs == (first,)
    assert result.duplicates[0].reason is DuplicateReason.CANONICAL_URL


def test_cross_provider_equivalent_content_matches_conservatively() -> None:
    first = _job(provider="source-a", external_id="a-1", url="https://a.example/1")
    repeated = _job(provider="source-b", external_id="b-9", url="https://b.example/9")

    result = JobDeduplicator().deduplicate((first, repeated))

    assert result.jobs == (first,)
    assert result.duplicates[0].reason is DuplicateReason.CONTENT_SIGNATURE


def test_historical_match_is_not_returned_as_a_new_canonical_job() -> None:
    historical = _job(provider="adzuna", external_id="123", url="https://a.example/123")
    rediscovered = _job(
        provider="adzuna",
        external_id="123",
        url="https://a.example/123?utm_source=weekly",
        discovered_at=_NOW + timedelta(days=7),
    )

    result = JobDeduplicator().deduplicate((rediscovered,), historical_jobs=(historical,))

    assert result.jobs == ()
    assert result.duplicates[0].occurrence_index == 0
    assert result.duplicates[0].canonical_job_id == historical.id
    assert result.duplicates[0].matched_historical is True


def test_url_alone_does_not_collapse_distinct_roles() -> None:
    first = _job(
        provider="source-a",
        external_id=None,
        url="https://jobs.example.com/current",
    )
    other_company = _job(
        provider="source-b",
        external_id=None,
        url="https://jobs.example.com/current",
        company_name="Different Corp",
    )

    result = JobDeduplicator().deduplicate((first, other_company))

    assert result.jobs == (first, other_company)
    assert result.duplicates == ()


def test_untrusted_external_ids_are_not_used_as_same_job_evidence() -> None:
    first = _job(
        provider="unstable",
        external_id="page-1",
        external_id_is_stable=False,
        url="https://jobs.example.com/first",
    )
    different = _job(
        provider="unstable",
        external_id="page-1",
        external_id_is_stable=False,
        url="https://jobs.example.com/second",
        description="A completely different role.",
    )

    result = JobDeduplicator().deduplicate((first, different))

    assert result.jobs == (first, different)
