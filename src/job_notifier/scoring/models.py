"""Policy and application values for filtering, scoring, and selection."""

from dataclasses import dataclass
from uuid import UUID

from pydantic import Field, model_validator

from job_notifier.domain.base import DomainModel
from job_notifier.domain.enums import JobRecommendation
from job_notifier.domain.jobs import JobPosting
from job_notifier.domain.scoring import FilterResult, JobMatchScore
from job_notifier.scoring.exceptions import JobScoringError


class ScoringWeights(DomainModel):
    """Configurable component ceilings that must describe a 100-point score."""

    skills: int = Field(default=30, ge=0, le=100)
    experience: int = Field(default=20, ge=0, le=100)
    title: int = Field(default=15, ge=0, le=100)
    seniority: int = Field(default=10, ge=0, le=100)
    industry: int = Field(default=10, ge=0, le=100)
    location: int = Field(default=5, ge=0, le=100)
    compensation: int = Field(default=5, ge=0, le=100)
    trajectory: int = Field(default=5, ge=0, le=100)

    @model_validator(mode="after")
    def validate_total(self) -> "ScoringWeights":
        if sum(self.model_dump().values()) != 100:
            raise ValueError("scoring weights must total 100")
        return self

    def component_limits(self) -> dict[str, int]:
        """Map structured score field names to their configured ceilings."""
        return {f"{name}_score": value for name, value in self.model_dump().items()}


class ScoringPolicy(DomainModel):
    """Versioned execution and score-validation policy for one scoring run."""

    version: str = Field(min_length=1)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    max_concurrency: int = Field(default=5, ge=1, le=100)
    max_jobs_to_score: int = Field(default=30, ge=1, le=500)
    max_selected_jobs: int = Field(default=10, ge=1, le=100)
    job_timeout_seconds: float = Field(default=60.0, gt=0)

    def validate_score(self, score: JobMatchScore) -> None:
        """Reject a score that exceeds any configured component ceiling."""
        if score.scoring_policy_version != self.version:
            raise JobScoringError("score metadata does not match the active scoring policy")
        for field_name, maximum in self.weights.component_limits().items():
            if getattr(score, field_name) > maximum:
                raise JobScoringError(f"{field_name} exceeds the configured maximum of {maximum}")


class StructuredJobScore(DomainModel):
    """Provider-neutral Pydantic schema returned by the semantic scorer."""

    total_score: int = Field(ge=0, le=100)
    skills_score: int = Field(ge=0, le=100)
    experience_score: int = Field(ge=0, le=100)
    title_score: int = Field(ge=0, le=100)
    seniority_score: int = Field(ge=0, le=100)
    industry_score: int = Field(ge=0, le=100)
    location_score: int = Field(ge=0, le=100)
    compensation_score: int = Field(ge=0, le=100)
    trajectory_score: int = Field(ge=0, le=100)
    strengths: tuple[str, ...] = ()
    gaps: tuple[str, ...] = ()
    missing_required_skills: tuple[str, ...] = ()
    recommendation: JobRecommendation
    explanation: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_total(self) -> "StructuredJobScore":
        component_total = sum(
            getattr(self, field_name) for field_name in ScoringWeights().component_limits()
        )
        if component_total != self.total_score:
            raise ValueError("total_score must equal the sum of all component scores")
        return self


@dataclass(frozen=True, slots=True)
class FilterDecision:
    """The deterministic eligibility decision for one canonical job."""

    job: JobPosting
    result: FilterResult


@dataclass(frozen=True, slots=True)
class ScoredJob:
    """One canonical job paired with its validated, versioned match score."""

    job: JobPosting
    score: JobMatchScore


@dataclass(frozen=True, slots=True)
class ScoringFailure:
    """An isolated per-job scoring failure suitable for run accounting."""

    job_id: UUID
    error_code: str


@dataclass(frozen=True, slots=True)
class ScoringBatchResult:
    """Failure-isolated semantic scores before deterministic ranking."""

    scored_jobs: tuple[ScoredJob, ...]
    failures: tuple[ScoringFailure, ...]


@dataclass(frozen=True, slots=True)
class RankedSelectionResult:
    """Deterministically ranked jobs and the bounded notification prefix."""

    ranked_jobs: tuple[ScoredJob, ...]
    selected_jobs: tuple[ScoredJob, ...]


@dataclass(frozen=True, slots=True)
class ScoringRunResult:
    """Complete transient Phase 4 output for later Phase 5 persistence."""

    filter_decisions: tuple[FilterDecision, ...]
    scored_jobs: tuple[ScoredJob, ...]
    scoring_failures: tuple[ScoringFailure, ...]
    ranked_jobs: tuple[ScoredJob, ...]
    selected_jobs: tuple[ScoredJob, ...]

    @property
    def partial_success(self) -> bool:
        """Return whether some eligible jobs scored while others failed."""
        return bool(self.scored_jobs and self.scoring_failures)
