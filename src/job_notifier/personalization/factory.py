"""Composition root for the Phase 2 personalization service."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx

from job_notifier.config import Settings
from job_notifier.exceptions import ConfigurationError
from job_notifier.llm.factory import create_openai_client
from job_notifier.persistence.database import Database
from job_notifier.persistence.unit_of_work import SqlAlchemyUnitOfWork
from job_notifier.personalization.profile_extractor import OpenAIProfileExtractor
from job_notifier.personalization.resume_parser import ResumeParser
from job_notifier.personalization.service import PersonalizationService
from job_notifier.personalization.website_parser import WebsiteParser


@asynccontextmanager
async def create_personalization_service(
    *,
    settings: Settings,
    database: Database,
) -> AsyncIterator[PersonalizationService]:
    """Own external clients and yield a production-wired personalization service."""
    personalization = settings.personalization
    profile_extraction_model = settings.llm.profile_extraction_model.strip()
    if not profile_extraction_model:
        raise ConfigurationError(
            "PROFILE_EXTRACTION_MODEL is required for website and resume ingestion"
        )
    openai_client = create_openai_client(settings.llm)
    website_client = httpx.AsyncClient(
        follow_redirects=False,
        headers={"User-Agent": personalization.website_user_agent},
        timeout=httpx.Timeout(
            connect=personalization.website_connect_timeout_seconds,
            read=personalization.website_read_timeout_seconds,
            write=personalization.website_read_timeout_seconds,
            pool=personalization.website_connect_timeout_seconds,
        ),
    )
    try:
        yield PersonalizationService(
            unit_of_work_factory=lambda: SqlAlchemyUnitOfWork(database.session_factory),
            resume_parser=ResumeParser(
                max_bytes=personalization.max_resume_bytes,
                max_characters=personalization.max_extracted_characters,
            ),
            website_parser=WebsiteParser(
                client=website_client,
                max_bytes=personalization.max_website_bytes,
                max_characters=personalization.max_extracted_characters,
                max_redirects=personalization.website_max_redirects,
                retry_attempts=personalization.website_retry_attempts,
            ),
            extractor=OpenAIProfileExtractor(
                client=openai_client,
                model_name=profile_extraction_model,
                temperature=settings.llm.temperature,
                max_output_tokens=settings.llm.profile_extraction_max_output_tokens,
            ),
            max_websites_per_request=personalization.max_websites_per_request,
        )
    finally:
        await website_client.aclose()
        await openai_client.close()
