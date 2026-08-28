"""Repository contracts and current SQLAlchemy implementations."""

from job_notifier.persistence.repositories.jobs import JobRepository
from job_notifier.persistence.repositories.notifications import NotificationRepository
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
from job_notifier.persistence.repositories.runs import SearchRunRepository
from job_notifier.persistence.repositories.schedules import ScheduleRepository
from job_notifier.persistence.repositories.users import SqlAlchemyUserRepository, UserRepository

__all__ = [
    "CandidateProfileRepository",
    "JobRepository",
    "NotificationRepository",
    "ProfileSourceRepository",
    "ScheduleRepository",
    "SearchPreferencesRepository",
    "SearchRunRepository",
    "SqlAlchemyCandidateProfileRepository",
    "SqlAlchemyProfileSourceRepository",
    "SqlAlchemySearchPreferencesRepository",
    "SqlAlchemyUserRepository",
    "UserRepository",
]
