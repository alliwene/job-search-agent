"""Tests for scoring policy and the structured-output model adapter."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest
from openai import AsyncOpenAI
from pydantic import ValidationError

from job_notifier.domain.enums import JobRecommendation, WorkArrangement
from job_notifier.domain.jobs import (
    JobPosting,
    SearchPreferences,
)
from job_notifier.domain.profiles import CandidateProfile
from job_notifier.scoring.exceptions import JobScoringError
from job_notifier.scoring.models import ScoringPolicy, ScoringWeights, StructuredJobScore
from job_notifier.scoring.prompts import SCORE_JOB_PROMPT_VERSION
from job_notifier.scoring.scorer import OpenAIJobScorer

_NOW = datetime(2026, 8, 29, 9, 0, tzinfo=UTC)


class _FakeResponses:
    def __init__(self, output: object) -> None:
        self.output = output
        self.calls: list[dict[str, Any]] = []

    async def parse(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        if isinstance(self.output, Exception):
            raise self.output
        return SimpleNamespace(output_parsed=self.output)


class _FakeClient:
    def __init__(self, output: object) -> None:
        self.responses = _FakeResponses(output)


def _profile() -> CandidateProfile:
    return CandidateProfile(
        profile_id=UUID(int=11),
        user_id=UUID(int=12),
        version=2,
        current_titles=("Platform Engineer",),
        skills=("Python", "Kubernetes"),
        years_experience=8,
    )


def _job() -> JobPosting:
    return JobPosting(
        id=UUID(int=21),
        source="example",
        company_name="Example Corp",
        title="Senior Platform Engineer",
        country="GB",
        location="Remote",
        remote_type=WorkArrangement.REMOTE,
        description="Build Python and Kubernetes services.",
        posted_at=_NOW,
        discovered_at=_NOW,
        canonical_url="https://jobs.example.test/21",
        content_hash="b" * 64,
        canonical_key="job-21",
    )


def _structured_score(**updates: object) -> StructuredJobScore:
    values: dict[str, object] = {
        "total_score": 89,
        "skills_score": 27,
        "experience_score": 18,
        "title_score": 14,
        "seniority_score": 8,
        "industry_score": 8,
        "location_score": 5,
        "compensation_score": 4,
        "trajectory_score": 5,
        "strengths": ("Direct Python evidence",),
        "gaps": ("Compensation ceiling is unknown",),
        "missing_required_skills": (),
        "recommendation": JobRecommendation.APPLY,
        "explanation": "Strong evidence-backed alignment.",
    }
    values.update(updates)
    return StructuredJobScore.model_validate(values)


def test_scoring_weights_must_total_one_hundred() -> None:
    with pytest.raises(ValidationError, match="total 100"):
        ScoringWeights(skills=29)


@pytest.mark.asyncio
async def test_openai_scorer_uses_structured_output_without_storage_or_identifiers() -> None:
    client = _FakeClient(_structured_score())
    scorer = OpenAIJobScorer(
        client=cast(AsyncOpenAI, client),
        model_name="score-model",
    )
    policy = ScoringPolicy(version="scoring-v1")

    score = await scorer.score(
        profile=_profile(),
        preferences=SearchPreferences(required_skills=("Python",)),
        job=_job(),
        policy=policy,
    )

    call = client.responses.calls[0]
    assert call["text_format"] is StructuredJobScore
    assert call["store"] is False
    assert call["model"] == "score-model"
    payload = json.loads(call["input"][1]["content"])
    assert "profile_id" not in payload["candidate_profile"]
    assert "user_id" not in payload["candidate_profile"]
    assert payload["scoring_policy"]["component_weights"]["skills"] == 30
    assert score.total_score == 89
    assert score.model_name == "score-model"
    assert score.prompt_version == SCORE_JOB_PROMPT_VERSION
    assert score.scoring_policy_version == "scoring-v1"


@pytest.mark.asyncio
async def test_openai_scorer_rejects_component_above_configured_weight() -> None:
    client = _FakeClient(_structured_score(total_score=93, skills_score=31))
    scorer = OpenAIJobScorer(
        client=cast(AsyncOpenAI, client),
        model_name="score-model",
    )

    with pytest.raises(JobScoringError, match="exceeds"):
        await scorer.score(
            profile=_profile(),
            preferences=SearchPreferences(),
            job=_job(),
            policy=ScoringPolicy(version="scoring-v1"),
        )


@pytest.mark.asyncio
async def test_openai_scorer_wraps_provider_validation_errors() -> None:
    scorer = OpenAIJobScorer(
        client=cast(AsyncOpenAI, _FakeClient(ValueError("invalid output"))),
        model_name="score-model",
    )

    with pytest.raises(JobScoringError, match="failed"):
        await scorer.score(
            profile=_profile(),
            preferences=SearchPreferences(),
            job=_job(),
            policy=ScoringPolicy(version="scoring-v1"),
        )
