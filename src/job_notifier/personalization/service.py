"""Transactional orchestration for profile ingestion, merging, and versioning."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.profiles import (
    ExtractedResumeProfile,
    ExtractedWebsiteProfile,
    ProfileFacts,
    ProfileSource,
)
from job_notifier.domain.unit_of_work import ProfileUnitOfWork
from job_notifier.exceptions import EntityNotFoundError
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import (
    safe_website_ingestion_error,
    safe_website_ingestion_inputs,
    safe_website_ingestion_output,
)
from job_notifier.personalization.exceptions import PersonalizationError, ProfileMergeError
from job_notifier.personalization.hashing import (
    candidate_profile_hash,
    facts_content_hash,
    source_processing_key,
)
from job_notifier.personalization.models import (
    ParsedWebsite,
    PersonalizationRequest,
    PersonalizationResult,
)
from job_notifier.personalization.profile_merger import ProfileMerger
from job_notifier.personalization.prompts import (
    EXTRACT_RESUME_PROMPT_VERSION,
    EXTRACT_WEBSITE_PROMPT_VERSION,
)
from job_notifier.personalization.resume_parser import ResumeParser
from job_notifier.personalization.website_parser import canonicalize_profile_url

UnitOfWorkFactory = Callable[[], ProfileUnitOfWork]
Clock = Callable[[], datetime]
UuidFactory = Callable[[], UUID]

_RESUME_SOURCE_KEY = "resume"
_MANUAL_SOURCE_KEY = "manual"
_MANUAL_PARSER_VERSION = "manual_facts_v1"


class ProfileExtractor(Protocol):
    @property
    def extractor_version(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def extract_resume(self, text: str) -> ExtractedResumeProfile: ...

    async def extract_website(self, text: str) -> ExtractedWebsiteProfile: ...


class WebsiteProfileParser(Protocol):
    async def parse(self, url: str) -> ParsedWebsite: ...


class PersonalizationService:
    """Coordinate external boundaries while keeping merge/version rules deterministic."""

    def __init__(
        self,
        *,
        unit_of_work_factory: UnitOfWorkFactory,
        resume_parser: ResumeParser,
        website_parser: WebsiteProfileParser,
        extractor: ProfileExtractor,
        merger: ProfileMerger | None = None,
        max_websites_per_request: int = 5,
        clock: Clock | None = None,
        uuid_factory: UuidFactory = uuid4,
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._resume_parser = resume_parser
        self._website_parser = website_parser
        self._extractor = extractor
        self._merger = merger or ProfileMerger()
        self._max_websites_per_request = max_websites_per_request
        self._clock = clock or (lambda: datetime.now(UTC))
        self._uuid_factory = uuid_factory

    async def personalize(self, request: PersonalizationRequest) -> PersonalizationResult:
        """Apply supplied source updates and return the current immutable profile version."""
        website_urls = _unique_urls(request.website_urls)
        if len(website_urls) > self._max_websites_per_request:
            raise PersonalizationError("too many website URLs in one personalization request")

        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("personalization clock must return a timezone-aware datetime")

        processed_source_ids: list[UUID] = []
        reused_source_ids: list[UUID] = []
        warnings: list[str] = []

        async with self._unit_of_work_factory() as unit_of_work:
            user = await unit_of_work.users.get(request.user_id)
            if user is None:
                raise EntityNotFoundError("user does not exist")
            if not user.is_active:
                raise PersonalizationError("inactive users cannot be personalized")

            current_profile = await unit_of_work.profiles.get_latest_for_user(
                user_id=request.user_id
            )

            if request.resume is not None:
                source_id, reused = await self._ingest_resume(
                    unit_of_work=unit_of_work,
                    user_id=request.user_id,
                    filename=request.resume.filename,
                    content=request.resume.content,
                    content_type=request.resume.content_type,
                    now=now,
                )
                (reused_source_ids if reused else processed_source_ids).append(source_id)

            for website_url in website_urls:
                try:
                    source_id, reused = await self._ingest_website(
                        unit_of_work=unit_of_work,
                        user_id=request.user_id,
                        website_url=website_url,
                        now=now,
                    )
                except PersonalizationError as error:
                    warnings.append(
                        f"website {website_url} could not be refreshed: {type(error).__name__}"
                    )
                    continue
                (reused_source_ids if reused else processed_source_ids).append(source_id)

            if request.manual_facts is not None:
                manual_result = await self._ingest_manual_facts(
                    unit_of_work=unit_of_work,
                    user_id=request.user_id,
                    facts=request.manual_facts,
                    now=now,
                )
                if manual_result is not None:
                    source_id, reused = manual_result
                    (reused_source_ids if reused else processed_source_ids).append(source_id)

            active_sources = await unit_of_work.profile_sources.list_active(user_id=request.user_id)
            if not active_sources:
                raise ProfileMergeError("no active profile source is available")

            profile_id = (
                current_profile.profile_id if current_profile is not None else self._uuid_factory()
            )
            proposed_profile = self._merger.merge(
                user_id=request.user_id,
                profile_id=profile_id,
                version=1 if current_profile is None else current_profile.version + 1,
                sources=active_sources,
            )
            profile_changed = current_profile is None or candidate_profile_hash(
                proposed_profile
            ) != candidate_profile_hash(current_profile)
            if profile_changed:
                await unit_of_work.profiles.add(
                    proposed_profile,
                    content_hash=candidate_profile_hash(proposed_profile),
                )
                profile = proposed_profile
            else:
                profile = current_profile
                if profile is None:
                    raise RuntimeError("profile comparison invariant failed")

            if request.search_preferences is not None:
                preferences = request.search_preferences
                await unit_of_work.search_preferences.put(
                    user_id=request.user_id,
                    profile_id=profile.profile_id,
                    preferences=preferences,
                )
            else:
                preferences = (
                    await unit_of_work.search_preferences.get(
                        user_id=request.user_id,
                        profile_id=profile.profile_id,
                    )
                    or SearchPreferences()
                )

            await unit_of_work.commit()

        return PersonalizationResult(
            profile=profile,
            search_preferences=preferences,
            processed_source_ids=tuple(processed_source_ids),
            reused_source_ids=tuple(reused_source_ids),
            profile_version_created=profile_changed,
            warnings=tuple(warnings),
        )

    async def _ingest_resume(
        self,
        *,
        unit_of_work: ProfileUnitOfWork,
        user_id: UUID,
        filename: str,
        content: bytes,
        content_type: str | None,
        now: datetime,
    ) -> tuple[UUID, bool]:
        parsed = await asyncio.to_thread(
            self._resume_parser.parse,
            filename=filename,
            content=content,
            content_type=content_type,
        )
        processing_key = source_processing_key(
            source_type=ProfileSourceType.RESUME,
            source_key=_RESUME_SOURCE_KEY,
            content_hash=parsed.content_hash,
            parser_version=parsed.parser_version,
            extractor_version=self._extractor.extractor_version,
            prompt_version=EXTRACT_RESUME_PROMPT_VERSION,
            model_name=self._extractor.model_name,
        )
        reused = await unit_of_work.profile_sources.find_processed(
            user_id=user_id,
            processing_key=processing_key,
        )
        if reused is not None:
            activated = await unit_of_work.profile_sources.activate(
                user_id=user_id,
                source_id=reused.id,
                superseded_at=now,
            )
            if activated is None:
                raise RuntimeError("processed resume source disappeared during activation")
            return activated.id, True

        facts = await self._extractor.extract_resume(parsed.text)
        source = ProfileSource(
            id=self._uuid_factory(),
            user_id=user_id,
            source_type=ProfileSourceType.RESUME,
            source_key=_RESUME_SOURCE_KEY,
            original_filename=filename,
            content_hash=parsed.content_hash,
            processing_key=processing_key,
            facts=facts,
            parser_version=parsed.parser_version,
            extractor_version=self._extractor.extractor_version,
            prompt_version=EXTRACT_RESUME_PROMPT_VERSION,
            model_name=self._extractor.model_name,
            ingested_at=now,
        )
        await unit_of_work.profile_sources.add(source, superseded_at=now)
        return source.id, False

    @trace_boundary(
        name="website.ingest",
        run_type="chain",
        process_inputs=safe_website_ingestion_inputs,
        process_outputs=safe_website_ingestion_output,
        process_error=safe_website_ingestion_error,
    )
    async def _ingest_website(
        self,
        *,
        unit_of_work: ProfileUnitOfWork,
        user_id: UUID,
        website_url: str,
        now: datetime,
    ) -> tuple[UUID, bool]:
        document = await self._website_parser.parse(website_url)
        processing_key = source_processing_key(
            source_type=ProfileSourceType.WEBSITE,
            source_key=document.source_url,
            content_hash=document.content_hash,
            parser_version=document.parser_version,
            extractor_version=self._extractor.extractor_version,
            prompt_version=EXTRACT_WEBSITE_PROMPT_VERSION,
            model_name=self._extractor.model_name,
        )
        reused = await unit_of_work.profile_sources.find_processed(
            user_id=user_id,
            processing_key=processing_key,
        )
        if reused is not None:
            activated = await unit_of_work.profile_sources.activate(
                user_id=user_id,
                source_id=reused.id,
                superseded_at=now,
            )
            if activated is None:
                raise RuntimeError("processed website source disappeared during activation")
            return activated.id, True

        facts = await self._extractor.extract_website(document.text)
        source = ProfileSource(
            id=self._uuid_factory(),
            user_id=user_id,
            source_type=ProfileSourceType.WEBSITE,
            source_key=document.source_url,
            source_uri=document.final_url,
            content_hash=document.content_hash,
            processing_key=processing_key,
            facts=facts,
            parser_version=document.parser_version,
            extractor_version=self._extractor.extractor_version,
            prompt_version=EXTRACT_WEBSITE_PROMPT_VERSION,
            model_name=self._extractor.model_name,
            ingested_at=now,
            fetched_at=document.fetched_at,
            http_status=document.http_status,
        )
        await unit_of_work.profile_sources.add(source, superseded_at=now)
        return source.id, False

    async def _ingest_manual_facts(
        self,
        *,
        unit_of_work: ProfileUnitOfWork,
        user_id: UUID,
        facts: ProfileFacts,
        now: datetime,
    ) -> tuple[UUID, bool] | None:
        if not facts.has_material_content():
            await unit_of_work.profile_sources.deactivate_slot(
                user_id=user_id,
                source_type=ProfileSourceType.MANUAL,
                source_key=_MANUAL_SOURCE_KEY,
                superseded_at=now,
            )
            return None

        content_hash = facts_content_hash(facts)
        processing_key = source_processing_key(
            source_type=ProfileSourceType.MANUAL,
            source_key=_MANUAL_SOURCE_KEY,
            content_hash=content_hash,
            parser_version=_MANUAL_PARSER_VERSION,
            extractor_version=None,
            prompt_version=None,
            model_name=None,
        )
        reused = await unit_of_work.profile_sources.find_processed(
            user_id=user_id,
            processing_key=processing_key,
        )
        if reused is not None:
            activated = await unit_of_work.profile_sources.activate(
                user_id=user_id,
                source_id=reused.id,
                superseded_at=now,
            )
            if activated is None:
                raise RuntimeError("processed manual source disappeared during activation")
            return activated.id, True

        source = ProfileSource(
            id=self._uuid_factory(),
            user_id=user_id,
            source_type=ProfileSourceType.MANUAL,
            source_key=_MANUAL_SOURCE_KEY,
            content_hash=content_hash,
            processing_key=processing_key,
            facts=facts,
            parser_version=_MANUAL_PARSER_VERSION,
            ingested_at=now,
        )
        await unit_of_work.profile_sources.add(source, superseded_at=now)
        return source.id, False


def _unique_urls(urls: tuple[str, ...]) -> tuple[str, ...]:
    unique: dict[str, None] = {}
    for url in urls:
        unique[canonicalize_profile_url(url)] = None
    return tuple(unique)
