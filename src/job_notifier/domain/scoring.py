"""Domain results for deterministic filtering and semantic scoring."""

from pydantic import Field, model_validator

from job_notifier.domain.enums import JobRecommendation
from job_notifier.domain.models import DomainModel


class FilterResult(DomainModel):
    """Explainable outcome from deterministic hard filters."""

    accepted: bool
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def require_rejection_reason(self) -> "FilterResult":
        if not self.accepted and not self.reasons:
            raise ValueError("a rejected job must include at least one reason")
        return self


class JobMatchScore(DomainModel):
    """Structured LLM score using the default version-one scoring weights."""

    total_score: int = Field(ge=0, le=100)
    skills_score: int = Field(ge=0, le=30)
    experience_score: int = Field(ge=0, le=20)
    title_score: int = Field(ge=0, le=15)
    seniority_score: int = Field(ge=0, le=10)
    industry_score: int = Field(ge=0, le=10)
    location_score: int = Field(ge=0, le=5)
    compensation_score: int = Field(ge=0, le=5)
    trajectory_score: int = Field(ge=0, le=5)
    strengths: tuple[str, ...] = ()
    gaps: tuple[str, ...] = ()
    missing_required_skills: tuple[str, ...] = ()
    recommendation: JobRecommendation
    explanation: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    scoring_policy_version: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_total(self) -> "JobMatchScore":
        component_total = (
            self.skills_score
            + self.experience_score
            + self.title_score
            + self.seniority_score
            + self.industry_score
            + self.location_score
            + self.compensation_score
            + self.trajectory_score
        )
        if component_total != self.total_score:
            raise ValueError("total_score must equal the sum of all component scores")
        return self
