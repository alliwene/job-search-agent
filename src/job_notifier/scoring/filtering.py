"""Explainable deterministic hard filters applied before any LLM request."""

import re
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from job_notifier.domain.models import JobPosting, SearchPreferences
from job_notifier.domain.scoring import FilterResult
from job_notifier.scoring.exceptions import ScoringConfigurationError

Clock = Callable[[], datetime]
_WHITESPACE = re.compile(r"\s+")


class FilterReason(StrEnum):
    """Stable reason codes retained for every hard-filter rejection."""

    JOB_TOO_OLD = "job_too_old"
    COUNTRY_EXCLUDED = "country_excluded"
    COMPANY_EXCLUDED = "company_excluded"
    TITLE_EXCLUDED = "title_excluded"
    KEYWORD_EXCLUDED = "keyword_excluded"
    EMPLOYMENT_TYPE_NOT_ALLOWED = "employment_type_not_allowed"
    SALARY_BELOW_MINIMUM = "salary_below_minimum"
    WORK_ARRANGEMENT_NOT_ALLOWED = "work_arrangement_not_allowed"
    REQUIRED_SKILL_MISSING = "required_skill_missing"
    REQUIRED_KEYWORD_MISSING = "required_keyword_missing"


class HardFilter:
    """Evaluate only explicit preferences against observable canonical job data."""

    def __init__(self, *, clock: Clock | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))

    def evaluate(self, job: JobPosting, preferences: SearchPreferences) -> FilterResult:
        """Return all applicable rejection reasons in stable policy order."""
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ScoringConfigurationError("hard-filter clock must return an aware datetime")

        reasons: list[str] = []
        if job.posted_at and job.posted_at < now - timedelta(days=preferences.max_job_age_days):
            reasons.append(FilterReason.JOB_TOO_OLD.value)

        if job.country and job.country in preferences.excluded_countries:
            reasons.append(FilterReason.COUNTRY_EXCLUDED.value)

        normalized_company = _normalize(job.company_name)
        if any(
            normalized_company == _normalize(company) for company in preferences.excluded_companies
        ):
            reasons.append(FilterReason.COMPANY_EXCLUDED.value)

        if any(_contains_phrase(job.title, title) for title in preferences.excluded_titles):
            reasons.append(FilterReason.TITLE_EXCLUDED.value)

        searchable_text = " ".join(
            (job.title, job.company_name, job.location or "", job.description)
        )
        if any(_contains_phrase(searchable_text, word) for word in preferences.excluded_keywords):
            reasons.append(FilterReason.KEYWORD_EXCLUDED.value)

        if (
            preferences.employment_types
            and job.employment_type is not None
            and job.employment_type not in preferences.employment_types
        ):
            reasons.append(FilterReason.EMPLOYMENT_TYPE_NOT_ALLOWED.value)

        if (
            preferences.minimum_salary is not None
            and job.salary_currency == preferences.salary_currency
            and job.salary_max is not None
            and job.salary_max < preferences.minimum_salary
        ):
            reasons.append(FilterReason.SALARY_BELOW_MINIMUM.value)

        if preferences.remote_preferences and job.remote_type not in preferences.remote_preferences:
            reasons.append(FilterReason.WORK_ARRANGEMENT_NOT_ALLOWED.value)

        role_evidence = " ".join((job.title, job.description))
        if any(
            skill and not _contains_phrase(role_evidence, skill)
            for skill in preferences.required_skills
        ):
            reasons.append(FilterReason.REQUIRED_SKILL_MISSING.value)

        if any(
            keyword and not _contains_phrase(searchable_text, keyword)
            for keyword in preferences.required_keywords
        ):
            reasons.append(FilterReason.REQUIRED_KEYWORD_MISSING.value)

        return FilterResult(accepted=not reasons, reasons=tuple(reasons))


def _normalize(value: str) -> str:
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFKC", value)).strip().casefold()


def _contains_phrase(text: str, phrase: str) -> bool:
    normalized_text = _normalize(text)
    normalized_phrase = _normalize(phrase)
    if not normalized_phrase:
        return False
    prefix = r"(?<!\w)" if normalized_phrase[0].isalnum() else ""
    suffix = r"(?!\w)" if normalized_phrase[-1].isalnum() else ""
    return re.search(f"{prefix}{re.escape(normalized_phrase)}{suffix}", normalized_text) is not None
