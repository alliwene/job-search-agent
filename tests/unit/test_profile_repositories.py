"""Persistence tests for Phase 2 profile history and ownership."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.jobs import SearchPreferences
from job_notifier.domain.profiles import (
    CandidateProfile,
    ProfileFacts,
    ProfileSource,
)
from job_notifier.persistence.orm import Base, UserRow
from job_notifier.persistence.repositories.profile_sources import (
    SqlAlchemyProfileSourceRepository,
)
from job_notifier.persistence.repositories.profiles import (
    SqlAlchemyCandidateProfileRepository,
    SqlAlchemySearchPreferencesRepository,
)
from job_notifier.personalization.hashing import facts_content_hash, source_processing_key

_NOW = datetime(2026, 8, 28, 8, 0, tzinfo=UTC)
_USER_ID = UUID("00000000-0000-0000-0000-000000000001")
_PROFILE_ID = UUID("00000000-0000-0000-0000-000000000002")


async def _database() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


@pytest.mark.asyncio
async def test_candidate_profile_versions_and_preferences_round_trip() -> None:
    engine, session_factory = await _database()
    try:
        async with session_factory() as session:
            session.add(
                UserRow(
                    id=_USER_ID,
                    is_active=True,
                    created_at=_NOW,
                    updated_at=_NOW,
                )
            )
            await session.commit()

        profile = CandidateProfile(
            profile_id=_PROFILE_ID,
            user_id=_USER_ID,
            version=1,
            headline="Applied AI Engineer",
            skills=("Python", "PostgreSQL"),
            source_ids=(UUID(int=10),),
        )
        preferences = SearchPreferences(
            desired_titles=("Staff AI Engineer",),
            preferred_locations=("Remote",),
            notification_email="alli@example.com",
        )
        async with session_factory() as session:
            profiles = SqlAlchemyCandidateProfileRepository(session)
            search_preferences = SqlAlchemySearchPreferencesRepository(session)
            await profiles.add(profile, content_hash="a" * 64)
            await search_preferences.put(
                user_id=_USER_ID,
                profile_id=_PROFILE_ID,
                preferences=preferences,
            )
            await session.commit()

        async with session_factory() as session:
            profiles = SqlAlchemyCandidateProfileRepository(session)
            search_preferences = SqlAlchemySearchPreferencesRepository(session)

            assert await profiles.get_latest_for_user(user_id=_USER_ID) == profile
            assert (
                await profiles.get_version(
                    user_id=_USER_ID,
                    profile_id=_PROFILE_ID,
                    version=1,
                )
                == profile
            )
            assert (
                await search_preferences.get(user_id=_USER_ID, profile_id=_PROFILE_ID)
                == preferences
            )
    finally:
        await engine.dispose()


def _resume_source(source_id: int, facts: ProfileFacts) -> ProfileSource:
    content_hash = facts_content_hash(facts)
    return ProfileSource(
        id=UUID(int=source_id),
        user_id=_USER_ID,
        source_type=ProfileSourceType.RESUME,
        source_key="resume",
        original_filename="resume.txt",
        content_hash=content_hash,
        processing_key=source_processing_key(
            source_type=ProfileSourceType.RESUME,
            source_key="resume",
            content_hash=content_hash,
            parser_version="resume-v1",
            extractor_version="extractor-v1",
            prompt_version="prompt-v1",
            model_name="model-v1",
        ),
        facts=facts,
        parser_version="resume-v1",
        extractor_version="extractor-v1",
        prompt_version="prompt-v1",
        model_name="model-v1",
        ingested_at=_NOW,
    )


@pytest.mark.asyncio
async def test_profile_source_repository_supersedes_slots_without_deleting_history() -> None:
    engine, session_factory = await _database()
    try:
        async with session_factory() as session:
            session.add(
                UserRow(
                    id=_USER_ID,
                    is_active=True,
                    created_at=_NOW,
                    updated_at=_NOW,
                )
            )
            await session.flush()
            repository = SqlAlchemyProfileSourceRepository(session)
            old_source = _resume_source(10, ProfileFacts(skills=("Python",)))
            new_source = _resume_source(11, ProfileFacts(skills=("Rust",)))

            await repository.add(old_source, superseded_at=_NOW)
            await session.flush()
            await repository.add(new_source, superseded_at=_NOW)
            await session.flush()

            assert await repository.list_active(user_id=_USER_ID) == (new_source,)
            historical = await repository.find_processed(
                user_id=_USER_ID,
                processing_key=old_source.processing_key,
            )
            assert historical is not None
            assert historical.is_active is False
            assert historical.superseded_at == _NOW
    finally:
        await engine.dispose()
