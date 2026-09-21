"""Tests for deterministic profile-source merge precedence."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.profiles import (
    ProfileFacts,
    ProfileSource,
)
from job_notifier.personalization.exceptions import ProfileMergeError
from job_notifier.personalization.hashing import facts_content_hash, source_processing_key
from job_notifier.personalization.profile_merger import ProfileMerger

_NOW = datetime(2026, 8, 28, tzinfo=UTC)
_USER_ID = UUID("00000000-0000-0000-0000-000000000001")
_PROFILE_ID = UUID("00000000-0000-0000-0000-000000000002")


def _source(
    source_id: int,
    source_type: ProfileSourceType,
    facts: ProfileFacts,
    *,
    source_key: str | None = None,
    user_id: UUID = _USER_ID,
) -> ProfileSource:
    key = source_key or source_type.value
    content_hash = facts_content_hash(facts)
    return ProfileSource(
        id=UUID(int=source_id),
        user_id=user_id,
        source_type=source_type,
        source_key=key,
        source_uri="https://example.com" if source_type is ProfileSourceType.WEBSITE else None,
        original_filename="resume.txt" if source_type is ProfileSourceType.RESUME else None,
        content_hash=content_hash,
        processing_key=source_processing_key(
            source_type=source_type,
            source_key=key,
            content_hash=content_hash,
            parser_version="parser-v1",
            extractor_version=None,
            prompt_version=None,
            model_name=None,
        ),
        facts=facts,
        parser_version="parser-v1",
        ingested_at=_NOW,
        fetched_at=_NOW if source_type is ProfileSourceType.WEBSITE else None,
        http_status=200 if source_type is ProfileSourceType.WEBSITE else None,
    )


def test_manual_scalars_win_while_explicit_skills_are_unioned() -> None:
    website = _source(
        30,
        ProfileSourceType.WEBSITE,
        ProfileFacts(headline="Website title", skills=("Go", "Python")),
    )
    resume = _source(
        20,
        ProfileSourceType.RESUME,
        ProfileFacts(headline="Resume title", skills=("Python", "PostgreSQL")),
    )
    manual = _source(
        10,
        ProfileSourceType.MANUAL,
        ProfileFacts(headline="Chosen title", skills=("Leadership",)),
    )

    profile = ProfileMerger().merge(
        user_id=_USER_ID,
        profile_id=_PROFILE_ID,
        version=1,
        sources=(website, manual, resume),
    )

    assert profile.headline == "Chosen title"
    assert profile.skills == ("Leadership", "Python", "PostgreSQL", "Go")
    assert profile.source_ids == (manual.id, resume.id, website.id)


def test_merge_is_stable_for_multiple_website_source_slots() -> None:
    source_b = _source(
        2,
        ProfileSourceType.WEBSITE,
        ProfileFacts(skills=("B",)),
        source_key="https://b.example",
    )
    source_a = _source(
        1,
        ProfileSourceType.WEBSITE,
        ProfileFacts(skills=("A",)),
        source_key="https://a.example",
    )

    profile = ProfileMerger().merge(
        user_id=_USER_ID,
        profile_id=_PROFILE_ID,
        version=1,
        sources=(source_b, source_a),
    )

    assert profile.skills == ("A", "B")
    assert profile.source_ids == (source_a.id, source_b.id)


def test_merge_rejects_cross_user_sources() -> None:
    source = _source(
        1,
        ProfileSourceType.MANUAL,
        ProfileFacts(skills=("Python",)),
        user_id=UUID(int=99),
    )

    with pytest.raises(ProfileMergeError, match="belong"):
        ProfileMerger().merge(
            user_id=_USER_ID,
            profile_id=_PROFILE_ID,
            version=1,
            sources=(source,),
        )
