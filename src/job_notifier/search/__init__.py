"""Provider-neutral job search, normalization, and deduplication."""

from job_notifier.search.deduplication import JobDeduplicator
from job_notifier.search.factory import create_job_search_service
from job_notifier.search.models import (
    DuplicateMatch,
    JobSearchResult,
    ProviderSearchOutcome,
)
from job_notifier.search.normalization import JobNormalizer, canonicalize_job_url
from job_notifier.search.registry import ProviderRegistration, ProviderRegistry
from job_notifier.search.service import JobSearchService

__all__ = [
    "DuplicateMatch",
    "JobDeduplicator",
    "JobNormalizer",
    "JobSearchResult",
    "JobSearchService",
    "ProviderRegistration",
    "ProviderRegistry",
    "ProviderSearchOutcome",
    "canonicalize_job_url",
    "create_job_search_service",
]
