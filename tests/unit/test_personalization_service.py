"""Acceptance-level tests for Phase 2 personalization orchestration."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import TracebackType
from typing import Self, cast
from uuid import UUID

import pytest

from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.profiles import (
    CandidateProfile,
    ExtractedResumeProfile,
    ExtractedWebsiteProfile,
    ProfileFacts,
    ProfileSource,
)
from job_notifier.domain.users import User
from job_notifier.personalization.exceptions import WebsiteFetchError
from job_notifier.personalization.hashing import hash_bytes
from job_notifier.personalization.models import ParsedWebsite, PersonalizationRequest, ResumeUpload
from job_notifier.personalization.resume_parser import ResumeParser
from job_notifier.personalization.service import PersonalizationService, UnitOfWorkFactory

_NOW = datetime(2026, 8, 28, 8, 0, tzinfo=UTC)
_USER_ID = UUID("00000000-0000-0000-0000-000000000001")


@dataclass
class _State:
    users: dict[UUID, User]
    sources: dict[UUID, ProfileSource] = field(default_factory=dict)
    profiles: list[CandidateProfile] = field(default_factory=list)
    preferences: dict[tuple[UUID, UUID], SearchPreferences] = field(default_factory=dict)
    commits: int = 0


class _Users:
    def __init__(self, state: _State) -> None:
        self._state = state

    async def get(self, user_id: UUID) -> User | None:
        return self._state.users.get(user_id)


class _Sources:
    def __init__(self, state: _State) -> None:
        self._state = state

    async def find_processed(self, *, user_id: UUID, processing_key: str) -> ProfileSource | None:
        return next(
            (
                source
                for source in self._state.sources.values()
                if source.user_id == user_id and source.processing_key == processing_key
            ),
            None,
        )

    async def list_active(self, *, user_id: UUID) -> Sequence[ProfileSource]:
        return tuple(
            source
            for source in self._state.sources.values()
            if source.user_id == user_id and source.is_active
        )

    async def add(self, source: ProfileSource, *, superseded_at: datetime) -> None:
        self._deactivate_slot(
            user_id=source.user_id,
            source_type=source.source_type,
            source_key=source.source_key,
            except_source_id=None,
            superseded_at=superseded_at,
        )
        self._state.sources[source.id] = source

    async def activate(
        self,
        *,
        user_id: UUID,
        source_id: UUID,
        superseded_at: datetime,
    ) -> ProfileSource | None:
        source = self._state.sources.get(source_id)
        if source is None or source.user_id != user_id:
            return None
        self._deactivate_slot(
            user_id=user_id,
            source_type=source.source_type,
            source_key=source.source_key,
            except_source_id=source.id,
            superseded_at=superseded_at,
        )
        active = source.model_copy(update={"is_active": True, "superseded_at": None})
        self._state.sources[source.id] = active
        return active

    async def deactivate_slot(
        self,
        *,
        user_id: UUID,
        source_type: ProfileSourceType,
        source_key: str,
        superseded_at: datetime,
    ) -> None:
        self._deactivate_slot(
            user_id=user_id,
            source_type=source_type,
            source_key=source_key,
            except_source_id=None,
            superseded_at=superseded_at,
        )

    def _deactivate_slot(
        self,
        *,
        user_id: UUID,
        source_type: ProfileSourceType,
        source_key: str,
        except_source_id: UUID | None,
        superseded_at: datetime,
    ) -> None:
        for source_id, source in tuple(self._state.sources.items()):
            if (
                source.user_id == user_id
                and source.source_type is source_type
                and source.source_key == source_key
                and source.id != except_source_id
                and source.is_active
            ):
                self._state.sources[source_id] = source.model_copy(
                    update={"is_active": False, "superseded_at": superseded_at}
                )


class _Profiles:
    def __init__(self, state: _State) -> None:
        self._state = state

    async def get_latest_for_user(self, *, user_id: UUID) -> CandidateProfile | None:
        owned = [profile for profile in self._state.profiles if profile.user_id == user_id]
        if not owned:
            return None
        return max(owned, key=lambda profile: profile.version)

    async def add(self, profile: CandidateProfile, *, content_hash: str) -> None:
        assert len(content_hash) == 64
        self._state.profiles.append(profile)


class _Preferences:
    def __init__(self, state: _State) -> None:
        self._state = state

    async def get(self, *, user_id: UUID, profile_id: UUID) -> SearchPreferences | None:
        return self._state.preferences.get((user_id, profile_id))

    async def put(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        preferences: SearchPreferences,
    ) -> None:
        self._state.preferences[(user_id, profile_id)] = preferences


class _FakeUnitOfWork:
    def __init__(self, state: _State) -> None:
        self._state = state
        self.users = _Users(state)
        self.profile_sources = _Sources(state)
        self.profiles = _Profiles(state)
        self.search_preferences = _Preferences(state)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del exception_type, exception, traceback

    async def commit(self) -> None:
        self._state.commits += 1

    async def rollback(self) -> None:
        return None


class _Extractor:
    extractor_version = "fake-extractor-v1"
    model_name = "fake-model"

    def __init__(self) -> None:
        self.resume_calls: list[str] = []
        self.website_calls: list[str] = []

    async def extract_resume(self, text: str) -> ExtractedResumeProfile:
        self.resume_calls.append(text)
        skill = "Rust" if "Rust" in text else "Python"
        return ExtractedResumeProfile(
            headline="Resume title",
            skills=(skill, "PostgreSQL"),
        )

    async def extract_website(self, text: str) -> ExtractedWebsiteProfile:
        self.website_calls.append(text)
        return ExtractedWebsiteProfile(
            headline="Website title",
            skills=("Python", "LLMs"),
        )


class _WebsiteParser:
    def __init__(self) -> None:
        self.fail = False
        self.calls: list[str] = []

    async def parse(self, url: str) -> ParsedWebsite:
        self.calls.append(url)
        if self.fail:
            raise WebsiteFetchError("temporary fetch failure")
        content = b"Applied AI Engineer using Python and LLMs"
        return ParsedWebsite(
            source_url=url,
            final_url=url,
            text=content.decode(),
            content_hash=hash_bytes(content),
            fetched_at=_NOW,
            http_status=200,
        )


def _service(
    state: _State,
    extractor: _Extractor,
    website_parser: _WebsiteParser,
) -> PersonalizationService:
    identifiers = (UUID(int=value) for value in range(100, 200))
    factory = cast(UnitOfWorkFactory, lambda: _FakeUnitOfWork(state))
    return PersonalizationService(
        unit_of_work_factory=factory,
        resume_parser=ResumeParser(max_bytes=10_000, max_characters=10_000),
        website_parser=website_parser,
        extractor=extractor,
        clock=lambda: _NOW,
        uuid_factory=lambda: next(identifiers),
    )


def _state() -> _State:
    return _State(
        users={
            _USER_ID: User(
                id=_USER_ID,
                created_at=_NOW,
                updated_at=_NOW,
            )
        }
    )


@pytest.mark.asyncio
async def test_cv_website_and_manual_inputs_create_a_versioned_profile() -> None:
    state = _state()
    extractor = _Extractor()
    website_parser = _WebsiteParser()
    service = _service(state, extractor, website_parser)
    preferences = SearchPreferences(
        desired_titles=("Staff AI Engineer",),
        preferred_locations=("Remote",),
    )
    request = PersonalizationRequest(
        user_id=_USER_ID,
        resume=ResumeUpload(
            filename="resume.txt",
            content=b"Python engineer using PostgreSQL",
            content_type="text/plain",
        ),
        website_urls=("https://profile.example/about",),
        manual_facts=ProfileFacts(
            headline="Chosen professional headline",
            skills=("Leadership",),
        ),
        search_preferences=preferences,
    )

    first = await service.personalize(request)

    assert first.profile.version == 1
    assert first.profile.headline == "Chosen professional headline"
    assert first.profile.skills == ("Leadership", "Python", "PostgreSQL", "LLMs")
    assert first.search_preferences == preferences
    assert len(first.processed_source_ids) == 3
    assert first.profile_version_created is True
    assert len(state.profiles) == 1

    repeated = await service.personalize(request)

    assert repeated.profile == first.profile
    assert repeated.profile_version_created is False
    assert len(repeated.reused_source_ids) == 3
    assert len(extractor.resume_calls) == 1
    assert len(extractor.website_calls) == 1
    assert len(state.profiles) == 1


@pytest.mark.asyncio
async def test_material_changes_version_profile_and_failed_refresh_preserves_last_source() -> None:
    state = _state()
    extractor = _Extractor()
    website_parser = _WebsiteParser()
    service = _service(state, extractor, website_parser)
    initial_request = PersonalizationRequest(
        user_id=_USER_ID,
        resume=ResumeUpload(filename="resume.txt", content=b"Python engineer"),
        website_urls=("https://profile.example/about",),
    )
    first = await service.personalize(initial_request)

    changed = await service.personalize(
        PersonalizationRequest(
            user_id=_USER_ID,
            resume=ResumeUpload(filename="resume.txt", content=b"Rust engineer"),
        )
    )

    assert changed.profile.profile_id == first.profile.profile_id
    assert changed.profile.version == 2
    assert changed.profile.skills == ("Rust", "PostgreSQL", "Python", "LLMs")

    website_parser.fail = True
    failed_refresh = await service.personalize(
        PersonalizationRequest(
            user_id=_USER_ID,
            website_urls=("https://profile.example/about",),
        )
    )

    assert failed_refresh.profile == changed.profile
    assert failed_refresh.profile_version_created is False
    assert failed_refresh.warnings
    active_websites = [
        source
        for source in state.sources.values()
        if source.source_type is ProfileSourceType.WEBSITE and source.is_active
    ]
    assert len(active_websites) == 1


@pytest.mark.asyncio
async def test_empty_manual_facts_clear_that_source_slot() -> None:
    state = _state()
    extractor = _Extractor()
    service = _service(state, extractor, _WebsiteParser())
    initial = await service.personalize(
        PersonalizationRequest(
            user_id=_USER_ID,
            resume=ResumeUpload(filename="resume.txt", content=b"Python engineer"),
            manual_facts=ProfileFacts(headline="Manual headline"),
        )
    )

    cleared = await service.personalize(
        PersonalizationRequest(user_id=_USER_ID, manual_facts=ProfileFacts())
    )

    assert initial.profile.headline == "Manual headline"
    assert cleared.profile.version == 2
    assert cleared.profile.headline == "Resume title"
    assert all(
        source.source_type is not ProfileSourceType.MANUAL
        for source in state.sources.values()
        if source.is_active
    )
