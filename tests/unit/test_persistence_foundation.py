"""Tests for metadata and repository ownership contracts without a live database."""

import inspect
import re
from pathlib import Path

import pytest

from job_notifier.config import DatabaseSettings
from job_notifier.persistence.database import Database
from job_notifier.persistence.orm import Base
from job_notifier.persistence.repositories.jobs import JobRepository
from job_notifier.persistence.repositories.notifications import NotificationRepository
from job_notifier.persistence.repositories.profiles import CandidateProfileRepository
from job_notifier.persistence.repositories.runs import SearchRunRepository
from job_notifier.persistence.repositories.schedules import ScheduleRepository

_PROJECT_ROOT = Path(__file__).parents[2]
_MIGRATION_NAME = re.compile(
    r"(?P<date>\d{4}-\d{2}-\d{2})_(?P<revision>[0-9a-f]{12})_[a-z0-9_]+\.py"
)


def test_foundation_metadata_contains_users_table() -> None:
    users = Base.metadata.tables["users"]

    assert tuple(users.primary_key.columns.keys()) == ("id",)
    assert {"id", "is_active", "created_at", "updated_at"} == set(users.columns.keys())


def test_personalization_metadata_preserves_sources_and_versions() -> None:
    assert {
        "profile_sources",
        "candidate_profiles",
        "candidate_profile_versions",
        "search_preferences",
    }.issubset(Base.metadata.tables)

    profile_sources = Base.metadata.tables["profile_sources"]
    active_slot = next(
        index for index in profile_sources.indexes if index.name == "uq_profile_sources_active_slot"
    )
    assert active_slot.unique is True
    assert tuple(column.name for column in active_slot.columns) == (
        "user_id",
        "source_type",
        "source_key",
    )

    versions = Base.metadata.tables["candidate_profile_versions"]
    assert tuple(versions.primary_key.columns.keys()) == ("profile_id", "version")


def test_migration_filename_contains_date_revision_and_slug() -> None:
    migration_files = tuple(sorted((_PROJECT_ROOT / "migrations" / "versions").glob("*.py")))

    assert migration_files
    for migration_file in migration_files:
        match = _MIGRATION_NAME.fullmatch(migration_file.name)
        assert match is not None
        revision = match.group("revision")
        assert f'revision: str = "{revision}"' in migration_file.read_text()


@pytest.mark.asyncio
async def test_database_uses_asyncpg_without_connecting() -> None:
    database = Database(DatabaseSettings(url="postgresql://user:password@localhost/jobs"))

    assert database.engine.url.drivername == "postgresql+asyncpg"
    assert database.engine.url.render_as_string(hide_password=True).endswith("@localhost/jobs")
    await database.dispose()


@pytest.mark.parametrize(
    ("repository", "method_name"),
    [
        (CandidateProfileRepository, "get_latest"),
        (JobRepository, "get"),
        (SearchRunRepository, "get"),
        (ScheduleRepository, "get"),
        (NotificationRepository, "get"),
    ],
)
def test_user_owned_repository_reads_require_user_id(
    repository: type[object],
    method_name: str,
) -> None:
    method = getattr(repository, method_name)
    assert "user_id" in inspect.signature(method).parameters
