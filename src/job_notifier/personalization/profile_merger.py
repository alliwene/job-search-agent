"""Deterministic profile-source precedence and union rules."""

import json
from collections.abc import Callable, Sequence
from uuid import UUID

from pydantic import BaseModel

from job_notifier.domain.enums import ProfileSourceType
from job_notifier.domain.profiles import (
    CandidateProfile,
    ProfileFacts,
    ProfileSource,
)
from job_notifier.personalization.exceptions import ProfileMergeError

_SOURCE_PRIORITY = {
    ProfileSourceType.MANUAL: 0,
    ProfileSourceType.RESUME: 1,
    ProfileSourceType.WEBSITE: 2,
}


class ProfileMerger:
    """Build one profile from active evidence using explicit, reproducible precedence."""

    def merge(
        self,
        *,
        user_id: UUID,
        profile_id: UUID,
        version: int,
        sources: Sequence[ProfileSource],
    ) -> CandidateProfile:
        """Merge active manual, resume, and website facts into one immutable version."""
        if not sources:
            raise ProfileMergeError("at least one active profile source is required")
        if any(source.user_id != user_id for source in sources):
            raise ProfileMergeError("profile sources must belong to the requested user")
        if any(not source.is_active for source in sources):
            raise ProfileMergeError("only active profile sources may be merged")

        ordered_sources = tuple(
            sorted(
                sources,
                key=lambda source: (
                    _SOURCE_PRIORITY[source.source_type],
                    source.source_key.casefold(),
                    str(source.id),
                ),
            )
        )
        facts = tuple(source.facts for source in ordered_sources)

        profile = CandidateProfile(
            profile_id=profile_id,
            user_id=user_id,
            version=version,
            headline=_first_text(facts, lambda item: item.headline),
            summary=_first_text(facts, lambda item: item.summary),
            current_titles=_merge_text(facts, lambda item: item.current_titles),
            historical_titles=_merge_text(facts, lambda item: item.historical_titles),
            skills=_merge_text(facts, lambda item: item.skills),
            technologies=_merge_text(facts, lambda item: item.technologies),
            industries=_merge_text(facts, lambda item: item.industries),
            years_experience=_first_value(facts, lambda item: item.years_experience),
            education=_merge_models(facts, lambda item: item.education),
            certifications=_merge_models(facts, lambda item: item.certifications),
            achievements=_merge_text(facts, lambda item: item.achievements),
            experience=_merge_models(facts, lambda item: item.experience),
            source_ids=tuple(source.id for source in ordered_sources),
        )
        if not ProfileFacts.model_validate(
            profile.model_dump(exclude={"profile_id", "user_id", "version", "source_ids"})
        ).has_material_content():
            raise ProfileMergeError("active profile sources contain no material professional facts")
        return profile


def _first_text(
    facts: Sequence[ProfileFacts],
    getter: Callable[[ProfileFacts], str | None],
) -> str | None:
    return next((value for item in facts if (value := getter(item))), None)


def _first_value(
    facts: Sequence[ProfileFacts],
    getter: Callable[[ProfileFacts], float | None],
) -> float | None:
    return next((value for item in facts if (value := getter(item)) is not None), None)


def _merge_text(
    facts: Sequence[ProfileFacts],
    getter: Callable[[ProfileFacts], tuple[str, ...]],
) -> tuple[str, ...]:
    values: list[str] = []
    seen: set[str] = set()
    for item in facts:
        for value in getter(item):
            key = value.casefold()
            if key not in seen:
                seen.add(key)
                values.append(value)
    return tuple(values)


def _merge_models[ModelT: BaseModel](
    facts: Sequence[ProfileFacts],
    getter: Callable[[ProfileFacts], tuple[ModelT, ...]],
) -> tuple[ModelT, ...]:
    values: list[ModelT] = []
    seen: set[str] = set()
    for item in facts:
        for value in getter(item):
            key = json.dumps(
                value.model_dump(mode="json"),
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            )
            if key not in seen:
                seen.add(key)
                values.append(value)
    return tuple(values)
