"""Concrete external job-search provider adapters."""

from job_notifier.search.providers.adzuna import AdzunaProvider
from job_notifier.search.providers.himalayas import HimalayasProvider
from job_notifier.search.providers.jooble import JoobleProvider
from job_notifier.search.providers.serpapi import SerpApiProvider

__all__ = ["AdzunaProvider", "HimalayasProvider", "JoobleProvider", "SerpApiProvider"]
