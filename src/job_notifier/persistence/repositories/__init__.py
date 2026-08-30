"""Repository contracts and current SQLAlchemy implementations."""

from job_notifier.persistence.repositories.identities import (
    SqlAlchemyUserIdentityRepository,
    UserIdentityRepository,
)
from job_notifier.persistence.repositories.jobs import (
    JobEvaluationRepository,
    JobFilterResultRepository,
    JobObservationRepository,
    JobRepository,
    SqlAlchemyJobEvaluationRepository,
    SqlAlchemyJobFilterResultRepository,
    SqlAlchemyJobObservationRepository,
    SqlAlchemyJobRepository,
)
from job_notifier.persistence.repositories.notifications import (
    NotificationRepository,
    SqlAlchemyNotificationRepository,
)
from job_notifier.persistence.repositories.profile_sources import (
    ProfileSourceRepository,
    SqlAlchemyProfileSourceRepository,
)
from job_notifier.persistence.repositories.profiles import (
    CandidateProfileRepository,
    SearchPreferencesRepository,
    SqlAlchemyCandidateProfileRepository,
    SqlAlchemySearchPreferencesRepository,
)
from job_notifier.persistence.repositories.runs import (
    SearchProviderRunRepository,
    SearchQueryRepository,
    SearchRunRepository,
    SqlAlchemySearchProviderRunRepository,
    SqlAlchemySearchQueryRepository,
    SqlAlchemySearchRunRepository,
)
from job_notifier.persistence.repositories.schedules import (
    ScheduleClaim,
    ScheduleRepository,
    SqlAlchemyScheduleRepository,
)
from job_notifier.persistence.repositories.users import SqlAlchemyUserRepository, UserRepository

__all__ = [
    "CandidateProfileRepository",
    "JobEvaluationRepository",
    "JobFilterResultRepository",
    "JobObservationRepository",
    "JobRepository",
    "NotificationRepository",
    "ProfileSourceRepository",
    "ScheduleClaim",
    "ScheduleRepository",
    "SearchPreferencesRepository",
    "SearchProviderRunRepository",
    "SearchQueryRepository",
    "SearchRunRepository",
    "SqlAlchemyCandidateProfileRepository",
    "SqlAlchemyJobEvaluationRepository",
    "SqlAlchemyJobFilterResultRepository",
    "SqlAlchemyJobObservationRepository",
    "SqlAlchemyJobRepository",
    "SqlAlchemyNotificationRepository",
    "SqlAlchemyProfileSourceRepository",
    "SqlAlchemyScheduleRepository",
    "SqlAlchemySearchPreferencesRepository",
    "SqlAlchemySearchProviderRunRepository",
    "SqlAlchemySearchQueryRepository",
    "SqlAlchemySearchRunRepository",
    "SqlAlchemyUserIdentityRepository",
    "SqlAlchemyUserRepository",
    "UserIdentityRepository",
    "UserRepository",
]
