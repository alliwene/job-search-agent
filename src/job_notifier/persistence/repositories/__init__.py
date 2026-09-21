"""SQLAlchemy repository implementations."""

from job_notifier.persistence.repositories.identities import (
    SqlAlchemyUserIdentityRepository,
)
from job_notifier.persistence.repositories.jobs import (
    SqlAlchemyJobEvaluationRepository,
    SqlAlchemyJobFilterResultRepository,
    SqlAlchemyJobObservationRepository,
    SqlAlchemyJobRepository,
)
from job_notifier.persistence.repositories.notifications import (
    SqlAlchemyNotificationRepository,
)
from job_notifier.persistence.repositories.profile_sources import (
    SqlAlchemyProfileSourceRepository,
)
from job_notifier.persistence.repositories.profiles import (
    SqlAlchemyCandidateProfileRepository,
    SqlAlchemySearchPreferencesRepository,
)
from job_notifier.persistence.repositories.runs import (
    SqlAlchemySearchProviderRunRepository,
    SqlAlchemySearchQueryRepository,
    SqlAlchemySearchRunRepository,
)
from job_notifier.persistence.repositories.schedules import (
    SqlAlchemyScheduleRepository,
)
from job_notifier.persistence.repositories.users import SqlAlchemyUserRepository

__all__ = [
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
]
