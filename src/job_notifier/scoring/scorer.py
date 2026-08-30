"""Provider-neutral scorer protocol and OpenAI Structured Outputs adapter."""

import json
from typing import Protocol

from openai import AsyncOpenAI, OpenAIError

from job_notifier.domain.models import CandidateProfile, JobPosting, SearchPreferences
from job_notifier.domain.scoring import JobMatchScore
from job_notifier.observability.decorators import trace_boundary
from job_notifier.observability.privacy import safe_job_score_inputs, safe_job_score_output
from job_notifier.observability.usage import record_openai_response_usage
from job_notifier.scoring.exceptions import JobScoringError
from job_notifier.scoring.models import ScoringPolicy, StructuredJobScore
from job_notifier.scoring.prompts import SCORE_JOB_PROMPT, SCORE_JOB_PROMPT_VERSION

OPENAI_JOB_SCORER_VERSION = "openai_responses_structured_v1"


class JobScorer(Protocol):
    """Score one eligible job without exposing a model provider to orchestration."""

    @property
    def scorer_version(self) -> str:
        """Return a stable implementation and parameter fingerprint."""
        ...

    @property
    def model_name(self) -> str:
        """Return the provider model identifier used for evaluations."""
        ...

    async def score(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        job: JobPosting,
        policy: ScoringPolicy,
    ) -> JobMatchScore:
        """Produce one validated, versioned score."""
        ...


class OpenAIJobScorer:
    """Score job fit with the OpenAI Responses API and a Pydantic output schema."""

    def __init__(
        self,
        *,
        client: AsyncOpenAI,
        model_name: str,
        temperature: float = 0.0,
        max_output_tokens: int = 2_048,
    ) -> None:
        if not model_name.strip():
            raise ValueError("a scoring model name is required")
        if max_output_tokens < 1:
            raise ValueError("scoring max output tokens must be positive")
        self._client = client
        self._model_name = model_name
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens

    @property
    def scorer_version(self) -> str:
        return (
            f"{OPENAI_JOB_SCORER_VERSION};"
            f"temperature={self._temperature:g};max_output_tokens={self._max_output_tokens}"
        )

    @property
    def model_name(self) -> str:
        return self._model_name

    @trace_boundary(
        name="llm.score",
        run_type="llm",
        process_inputs=safe_job_score_inputs,
        process_outputs=safe_job_score_output,
    )
    async def score(
        self,
        *,
        profile: CandidateProfile,
        preferences: SearchPreferences,
        job: JobPosting,
        policy: ScoringPolicy,
    ) -> JobMatchScore:
        """Return a score with adapter-owned model, prompt, and policy metadata."""
        input_payload = _scoring_input(profile, preferences, job, policy)
        try:
            response = await self._client.responses.parse(
                model=self._model_name,
                input=[
                    {"role": "system", "content": SCORE_JOB_PROMPT},
                    {"role": "user", "content": input_payload},
                ],
                text_format=StructuredJobScore,
                max_output_tokens=self._max_output_tokens,
                temperature=self._temperature,
                store=False,
            )
            record_openai_response_usage(response)
        except (OpenAIError, ValueError) as error:
            raise JobScoringError("structured job scoring failed") from error

        structured_score = response.output_parsed
        if structured_score is None:
            raise JobScoringError("structured job scoring produced no score")
        try:
            score = JobMatchScore(
                **structured_score.model_dump(),
                model_name=self._model_name,
                prompt_version=SCORE_JOB_PROMPT_VERSION,
                scoring_policy_version=policy.version,
            )
            policy.validate_score(score)
        except ValueError as error:
            raise JobScoringError("structured job score violated the scoring policy") from error
        return score


def _scoring_input(
    profile: CandidateProfile,
    preferences: SearchPreferences,
    job: JobPosting,
    policy: ScoringPolicy,
) -> str:
    profile_fields = profile.model_dump(
        mode="json",
        exclude={"profile_id", "user_id", "version", "source_ids"},
    )
    job_fields = job.model_dump(
        mode="json",
        exclude={"id", "external_id", "canonical_key", "content_hash"},
    )
    payload = {
        "candidate_profile": profile_fields,
        "job_posting": job_fields,
        "scoring_policy": {
            "component_weights": policy.weights.model_dump(mode="json"),
            "version": policy.version,
        },
        "search_preferences": preferences.model_dump(mode="json"),
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
