"""Pure business models and interfaces."""

from job_notifier.domain.enums import (
    DuplicateReason,
    EmploymentType,
    JobRecommendation,
    LocationPolicy,
    NotificationStatus,
    ProfileSourceType,
    ProviderSearchStatus,
    RemoteEligibilityScope,
    SearchRunStatus,
    TriggerType,
    VisaSponsorship,
    WorkArrangement,
)
from job_notifier.domain.history import (
    JobEvaluation,
    JobFilterRecord,
    JobObservation,
    SearchHistory,
    SearchProviderRun,
    SearchQueryRecord,
)
from job_notifier.domain.jobs import (
    JobPosting,
    JobSearchRequest,
    ProviderSearchTarget,
    RawJob,
    SearchPreferences,
    SearchQuery,
)
from job_notifier.domain.notifications import (
    Notification,
    NotificationResult,
)
from job_notifier.domain.operations import Readiness
from job_notifier.domain.profiles import (
    CandidateProfile,
    Certification,
    Education,
    ExtractedResumeProfile,
    ExtractedWebsiteProfile,
    ProfileFacts,
    ProfileSource,
    WorkExperience,
)
from job_notifier.domain.runs import SearchRun
from job_notifier.domain.schedules import JobSearchSchedule
from job_notifier.domain.scheduling import next_utc_occurrence, normalize_cron_expression
from job_notifier.domain.scoring import FilterResult, JobMatchScore
from job_notifier.domain.users import User

__all__ = [
    "CandidateProfile",
    "Certification",
    "DuplicateReason",
    "Education",
    "EmploymentType",
    "ExtractedResumeProfile",
    "ExtractedWebsiteProfile",
    "FilterResult",
    "JobEvaluation",
    "JobFilterRecord",
    "JobMatchScore",
    "JobObservation",
    "JobPosting",
    "JobRecommendation",
    "JobSearchRequest",
    "JobSearchSchedule",
    "LocationPolicy",
    "Notification",
    "NotificationResult",
    "NotificationStatus",
    "ProfileFacts",
    "ProfileSource",
    "ProfileSourceType",
    "ProviderSearchStatus",
    "ProviderSearchTarget",
    "RawJob",
    "Readiness",
    "RemoteEligibilityScope",
    "SearchHistory",
    "SearchPreferences",
    "SearchProviderRun",
    "SearchQuery",
    "SearchQueryRecord",
    "SearchRun",
    "SearchRunStatus",
    "TriggerType",
    "User",
    "VisaSponsorship",
    "WorkArrangement",
    "WorkExperience",
    "next_utc_occurrence",
    "normalize_cron_expression",
]
