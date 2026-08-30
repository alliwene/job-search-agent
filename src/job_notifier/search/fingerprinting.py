"""Stable identity and content fingerprints for canonical jobs."""

import hashlib
import json

from job_notifier.domain.models import JobPosting
from job_notifier.search.models import DuplicateReason


def stable_hash(*components: str) -> str:
    """Hash a length-delimited sequence without ambiguous concatenation."""
    digest = hashlib.sha256()
    for component in components:
        encoded = component.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, byteorder="big"))
        digest.update(encoded)
    return digest.hexdigest()


def job_content_hash(
    *,
    title: str,
    company_name: str,
    country: str | None,
    location: str | None,
    description: str,
    salary_min: int | None,
    salary_max: int | None,
    salary_currency: str | None,
    employment_type: str | None,
    remote_eligibility_scope: str,
    remote_eligible_countries: tuple[str, ...],
    visa_sponsorship: str,
) -> str:
    """Fingerprint normalized material listing content."""
    payload = {
        "company_name": company_name,
        "country": country,
        "description": description,
        "employment_type": employment_type,
        "location": location,
        "remote_eligibility_scope": remote_eligibility_scope,
        "remote_eligible_countries": remote_eligible_countries,
        "salary_currency": salary_currency,
        "salary_max": salary_max,
        "salary_min": salary_min,
        "title": title,
        "visa_sponsorship": visa_sponsorship,
    }
    return stable_hash(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    )


def canonical_job_key(
    *,
    source: str,
    external_id: str | None,
    canonical_url: str,
    company_name: str,
    title: str,
    location: str | None,
) -> str:
    """Create a stable canonical identity, preferring a provider's durable listing ID."""
    if external_id:
        return stable_hash("provider_external_id", source.casefold(), external_id)
    return stable_hash(
        "url_role",
        canonical_url,
        company_name.casefold(),
        title.casefold(),
        (location or "").casefold(),
    )


def job_fingerprint(job: JobPosting) -> str:
    """Create a full deterministic fingerprint for audits and cache keys."""
    return stable_hash(
        job.source.casefold(),
        job.external_id or "",
        job.company_name.casefold(),
        job.title.casefold(),
        (job.location or "").casefold(),
        job.canonical_url,
        job.content_hash,
    )


def duplicate_evidence(job: JobPosting) -> tuple[tuple[DuplicateReason, str], ...]:
    """Return conservative same-job evidence from strongest to weakest."""
    evidence: list[tuple[DuplicateReason, str]] = []
    if job.external_id and job.external_id_is_stable:
        evidence.append(
            (
                DuplicateReason.PROVIDER_EXTERNAL_ID,
                stable_hash(job.source.casefold(), job.external_id),
            )
        )
    evidence.append(
        (
            DuplicateReason.CANONICAL_URL,
            stable_hash(
                job.canonical_url,
                job.company_name.casefold(),
                job.title.casefold(),
            ),
        )
    )
    evidence.append(
        (
            DuplicateReason.CONTENT_SIGNATURE,
            stable_hash(
                job.company_name.casefold(),
                job.title.casefold(),
                (job.location or "").casefold(),
                job.content_hash,
            ),
        )
    )
    return tuple(evidence)
