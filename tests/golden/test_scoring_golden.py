"""Golden Phase 4 cases using fixed model outputs and no live LLM calls."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from job_notifier.domain.enums import WorkArrangement
from job_notifier.domain.jobs import (
    JobPosting,
    SearchPreferences,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.domain.scoring import JobMatchScore
from job_notifier.scoring.filtering import HardFilter
from job_notifier.scoring.models import ScoringPolicy, StructuredJobScore
from job_notifier.scoring.service import JobScoringService

_NOW = datetime(2026, 8, 29, 9, 0, tzinfo=UTC)
_CASES_PATH = Path(__file__).with_name("scoring_cases.json")


class _GoldenScorer:
    def __init__(self, outputs: dict[str, StructuredJobScore]) -> None:
        self._outputs = outputs
        self.called: list[str] = []

    @property
    def scorer_version(self) -> str:
        return "golden-v1"

    @property
    def model_name(self) -> str:
        return "golden-model"

    async def score(
        self,
        *,
        profile: object,
        preferences: object,
        job: JobPosting,
        policy: ScoringPolicy,
    ) -> JobMatchScore:
        del profile, preferences
        self.called.append(job.canonical_key)
        structured = self._outputs[job.canonical_key]
        score = JobMatchScore(
            **structured.model_dump(),
            model_name=self.model_name,
            prompt_version="score_job_v1",
            scoring_policy_version=policy.version,
        )
        policy.validate_score(score)
        return score


@pytest.mark.asyncio
async def test_golden_filter_score_and_selection_cases() -> None:
    fixture: dict[str, Any] = json.loads(_CASES_PATH.read_text())
    cases: list[dict[str, Any]] = fixture["cases"]
    jobs = tuple(_job(index + 1, case) for index, case in enumerate(cases))
    outputs = {
        case["key"]: StructuredJobScore.model_validate(case["score"])
        for case in cases
        if case["score"] is not None
    }
    scorer = _GoldenScorer(outputs)
    service = JobScoringService(
        scorer=scorer,
        hard_filter=HardFilter(clock=lambda: _NOW),
        policy=ScoringPolicy(version="scoring-v1", max_selected_jobs=5),
    )
    profile = CandidateProfile(
        profile_id=UUID(int=100),
        user_id=UUID(int=101),
        version=3,
        current_titles=("Senior Platform Engineer",),
        skills=("Python", "Kubernetes"),
        industries=("Financial services",),
        years_experience=9,
    )
    preferences = SearchPreferences(
        remote_preferences=(WorkArrangement.REMOTE,),
        required_skills=("Python",),
        minimum_match_score=80,
    )

    result = await service.evaluate(jobs=jobs, profile=profile, preferences=preferences)

    decisions = {
        decision.job.canonical_key: decision.result.accepted for decision in result.filter_decisions
    }
    assert decisions == {case["key"]: case["accepted"] for case in cases}
    assert set(scorer.called) == {case["key"] for case in cases if case["accepted"]}
    assert tuple(item.job.canonical_key for item in result.selected_jobs) == (
        "excellent_fit",
        "strong_fit",
    )
    assert {item.job.canonical_key for item in result.selected_jobs} == {
        case["key"] for case in cases if case["selected"]
    }


def _job(number: int, case: dict[str, Any]) -> JobPosting:
    return JobPosting(
        id=UUID(int=number),
        source="golden",
        company_name="Example Corp",
        title=case["title"],
        country="GB",
        location="United Kingdom",
        remote_type=WorkArrangement(case["remote_type"]),
        description=case["description"],
        posted_at=_NOW - timedelta(hours=number),
        discovered_at=_NOW,
        canonical_url=f"https://jobs.example.test/{case['key']}",
        content_hash=f"{number:x}".rjust(64, "0"),
        canonical_key=case["key"],
    )
