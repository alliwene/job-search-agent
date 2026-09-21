"""Provider-independent canonical job normalization."""

import html
import re
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from uuid import UUID, uuid5

from job_notifier.domain.enums import VisaSponsorship, WorkArrangement
from job_notifier.domain.jobs import (
    JobPosting,
    RawJob,
)
from job_notifier.search.exceptions import JobNormalizationError
from job_notifier.search.fingerprinting import canonical_job_key, job_content_hash

Clock = Callable[[], datetime]

_JOB_NAMESPACE = UUID("5a334892-eaa1-4d37-ad95-d6fabf33bf21")
_WHITESPACE = re.compile(r"\s+")
_REPEATED_SLASHES = re.compile(r"/{2,}")
_TITLE_VARIANTS = (
    (re.compile(r"\bSr\.?(?=\s|$)", re.IGNORECASE), "Senior"),
    (re.compile(r"\bJr\.?(?=\s|$)", re.IGNORECASE), "Junior"),
)
_TRACKING_PARAMETERS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "ref",
    "referrer",
    "trackingid",
}
_REMOTE_TERMS = ("remote", "work from home", "home-based", "telecommute")
_ONSITE_TERMS = ("on-site", "onsite", "on site")
_SPONSORSHIP_UNAVAILABLE = (
    re.compile(r"\bno (?:visa |employment )?sponsorship\b", re.IGNORECASE),
    re.compile(
        r"\b(?:do(?:es)? not|will not|unable to) "
        r"(?:offer |provide )?(?:visa )?sponsorship\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bwithout (?:the need for )?(?:visa )?sponsorship\b", re.IGNORECASE),
)
_SPONSORSHIP_AVAILABLE = (
    re.compile(r"\b(?:visa )?sponsorship (?:is )?(?:available|provided|offered)\b", re.IGNORECASE),
    re.compile(r"\b(?:offer|provide) visa sponsorship\b", re.IGNORECASE),
    re.compile(r"\bopen to sponsorship\b", re.IGNORECASE),
    re.compile(r"\bsponsor(?:ing)? (?:work )?visas\b", re.IGNORECASE),
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._suppressed_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag.casefold() in {"script", "style", "template"}:
            self._suppressed_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style", "template"} and self._suppressed_depth:
            self._suppressed_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._suppressed_depth == 0:
            self._parts.append(data)

    def text(self) -> str:
        return " ".join(self._parts)


class JobNormalizer:
    """Convert provider-neutral raw listings into stable canonical jobs."""

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))

    def normalize(self, raw_job: RawJob) -> JobPosting:
        """Normalize one raw listing and derive its stable identity fingerprints."""
        title = normalize_title(raw_job.title)
        company_name = normalize_text(raw_job.company_name)
        location = normalize_location(raw_job.location)
        description = normalize_description(raw_job.description)
        if not title or not company_name or not description:
            raise JobNormalizationError("job title, company, and description must remain non-empty")

        canonical_url = canonicalize_job_url(raw_job.url)
        discovered_at = self._clock()
        if discovered_at.tzinfo is None or discovered_at.utcoffset() is None:
            raise JobNormalizationError("normalizer clock must return a timezone-aware datetime")

        remote_type = raw_job.remote_type or infer_work_arrangement(
            title=title,
            location=location,
            description=description,
        )
        visa_sponsorship = raw_job.visa_sponsorship
        if visa_sponsorship is VisaSponsorship.UNKNOWN:
            visa_sponsorship = infer_visa_sponsorship(description)
        content_hash = job_content_hash(
            title=title,
            company_name=company_name,
            country=raw_job.country,
            location=location,
            description=description,
            salary_min=raw_job.salary_min,
            salary_max=raw_job.salary_max,
            salary_currency=raw_job.salary_currency,
            employment_type=(
                raw_job.employment_type.value if raw_job.employment_type is not None else None
            ),
            remote_eligibility_scope=raw_job.remote_eligibility_scope.value,
            remote_eligible_countries=raw_job.remote_eligible_countries,
            visa_sponsorship=visa_sponsorship.value,
        )
        key = canonical_job_key(
            source=raw_job.provider,
            external_id=(raw_job.external_id if raw_job.external_id_is_stable else None),
            canonical_url=canonical_url,
            company_name=company_name,
            title=title,
            location=location,
        )
        return JobPosting(
            id=uuid5(_JOB_NAMESPACE, key),
            external_id=raw_job.external_id,
            external_id_is_stable=raw_job.external_id_is_stable,
            source=normalize_text(raw_job.provider).casefold(),
            company_name=company_name,
            title=title,
            country=raw_job.country,
            location=location,
            remote_type=remote_type,
            remote_eligibility_scope=raw_job.remote_eligibility_scope,
            remote_eligible_countries=raw_job.remote_eligible_countries,
            visa_sponsorship=visa_sponsorship,
            description=description,
            salary_min=raw_job.salary_min,
            salary_max=raw_job.salary_max,
            salary_currency=raw_job.salary_currency,
            posted_at=raw_job.posted_at,
            discovered_at=discovered_at,
            canonical_url=canonical_url,
            employment_type=raw_job.employment_type,
            content_hash=content_hash,
            canonical_key=key,
        )


def normalize_text(value: str) -> str:
    """Normalize Unicode, HTML entities, and whitespace for a display field."""
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFKC", html.unescape(value))).strip()


def normalize_title(value: str) -> str:
    """Normalize common unambiguous title abbreviations without changing role meaning."""
    normalized = normalize_text(value)
    for pattern, replacement in _TITLE_VARIANTS:
        normalized = pattern.sub(replacement, normalized)
    return normalized


def normalize_location(value: str | None) -> str | None:
    """Normalize common location separators and repeated components."""
    if value is None:
        return None
    normalized = normalize_text(value.replace("|", ",").replace(";", ","))
    components: list[str] = []
    seen: set[str] = set()
    for component in normalized.split(","):
        cleaned = component.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            components.append(cleaned)
    return ", ".join(components) or None


def normalize_description(value: str) -> str:
    """Remove markup and normalize a provider's description snippet."""
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
    except Exception as error:
        raise JobNormalizationError("job description markup could not be parsed") from error
    return normalize_text(parser.text())


def canonicalize_job_url(value: str) -> str:
    """Remove tracking data and normalize an absolute HTTP(S) job URL."""
    try:
        parsed = urlsplit(normalize_text(value))
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise JobNormalizationError("job URL is invalid") from error
    if parsed.scheme.casefold() not in {"http", "https"} or not hostname:
        raise JobNormalizationError("job URL must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password:
        raise JobNormalizationError("job URL must not contain credentials")

    scheme = parsed.scheme.casefold()
    try:
        normalized_host = hostname.encode("idna").decode("ascii").casefold()
    except UnicodeError as error:
        raise JobNormalizationError("job URL hostname is invalid") from error
    if ":" in normalized_host:
        normalized_host = f"[{normalized_host}]"
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        normalized_host = f"{normalized_host}:{port}"

    path = quote(_REPEATED_SLASHES.sub("/", parsed.path or "/"), safe="/%:@-._~!$&'()*+,;=")
    if path != "/":
        path = path.rstrip("/")
    query_pairs: list[tuple[str, str]] = []
    for raw_key, raw_item in parse_qsl(str(parsed.query), keep_blank_values=True):
        key = str(raw_key)
        item = str(raw_item)
        if not _is_tracking_parameter(key):
            query_pairs.append((key, item))
    query_pairs.sort(key=lambda pair: (pair[0].casefold(), pair[1]))
    query = urlencode(query_pairs, doseq=True)
    return urlunsplit((scheme, normalized_host, path, query, ""))


def infer_work_arrangement(
    *,
    title: str,
    location: str | None,
    description: str,
) -> WorkArrangement | None:
    """Infer only explicit remote/hybrid/onsite wording in provider content."""
    evidence = " ".join((title, location or "", description)).casefold()
    if "hybrid" in evidence:
        return WorkArrangement.HYBRID
    if any(term in evidence for term in _REMOTE_TERMS) and "not remote" not in evidence:
        return WorkArrangement.REMOTE
    if any(term in evidence for term in _ONSITE_TERMS):
        return WorkArrangement.ONSITE
    return None


def infer_visa_sponsorship(description: str) -> VisaSponsorship:
    """Classify only unambiguous sponsorship wording; leave all other text unknown."""
    if any(pattern.search(description) for pattern in _SPONSORSHIP_UNAVAILABLE):
        return VisaSponsorship.UNAVAILABLE
    if any(pattern.search(description) for pattern in _SPONSORSHIP_AVAILABLE):
        return VisaSponsorship.AVAILABLE
    return VisaSponsorship.UNKNOWN


def _is_tracking_parameter(key: str) -> bool:
    normalized = key.casefold()
    return normalized.startswith("utm_") or normalized in _TRACKING_PARAMETERS
