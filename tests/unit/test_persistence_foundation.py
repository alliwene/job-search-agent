"""Tests for metadata and repository ownership contracts without a live database."""

import inspect
import re
from pathlib import Path
from typing import cast

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import String, Text, UniqueConstraint

from job_notifier.config import DatabaseSettings
from job_notifier.constants import DATABASE_SCHEMA_REVISION
from job_notifier.persistence.database import Database
from job_notifier.persistence.orm import Base
from job_notifier.persistence.repositories.jobs import (
    JobEvaluationRepository,
    JobFilterResultRepository,
    JobObservationRepository,
    JobRepository,
)
from job_notifier.persistence.repositories.notifications import NotificationRepository
from job_notifier.persistence.repositories.profiles import CandidateProfileRepository
from job_notifier.persistence.repositories.runs import (
    SearchProviderRunRepository,
    SearchQueryRepository,
    SearchRunRepository,
)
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


def test_phase_five_metadata_contains_complete_business_history() -> None:
    assert {
        "search_runs",
        "search_queries",
        "search_provider_runs",
        "jobs",
        "job_observations",
        "job_filter_results",
        "job_evaluations",
        "notifications",
    }.issubset(Base.metadata.tables)

    notifications = Base.metadata.tables["notifications"]
    idempotency_constraint = cast(
        UniqueConstraint,
        next(
            constraint
            for constraint in notifications.constraints
            if constraint.name == "uq_notifications_user_idempotency_key"
        ),
    )
    assert tuple(column.name for column in idempotency_constraint.columns) == (
        "user_id",
        "idempotency_key",
    )

    evaluations = Base.metadata.tables["job_evaluations"]
    assert {"rank_position", "selected", "profile_version", "prompt_version"}.issubset(
        evaluations.columns.keys()
    )


@pytest.mark.parametrize(
    ("table_name", "column_name"),
    [
        ("jobs", "external_id"),
        ("jobs", "company_name"),
        ("jobs", "title"),
        ("jobs", "location"),
        ("job_observations", "external_id"),
    ],
)
def test_provider_controlled_job_fields_do_not_have_database_length_limits(
    table_name: str,
    column_name: str,
) -> None:
    column_type = Base.metadata.tables[table_name].columns[column_name].type

    assert isinstance(column_type, Text)


def test_phase_eight_metadata_contains_due_schedule_claim_state() -> None:
    schedules = Base.metadata.tables["schedules"]

    assert {
        "timezone",
        "local_cron_expression",
        "last_run_at",
        "next_run_at",
        "claim_token",
        "claimed_until",
    }.issubset(schedules.columns.keys())
    assert {index.name for index in schedules.indexes} >= {
        "ix_schedules_due",
        "ix_schedules_user",
    }


def test_phase_nine_metadata_maps_external_subjects_without_email_identity() -> None:
    identities = Base.metadata.tables["user_identities"]

    assert {
        "id",
        "user_id",
        "provider",
        "issuer",
        "subject",
        "created_at",
        "last_seen_at",
    } == set(identities.columns.keys())
    assert "email" not in identities.columns
    external_subject = cast(
        UniqueConstraint,
        next(
            constraint
            for constraint in identities.constraints
            if constraint.name == "uq_user_identities_external_subject"
        ),
    )
    assert tuple(column.name for column in external_subject.columns) == (
        "provider",
        "issuer",
        "subject",
    )


def test_phase_ten_metadata_tracks_content_free_run_usage() -> None:
    usage = Base.metadata.tables["search_run_usage"]

    assert {
        "search_run_id",
        "user_id",
        "llm_calls",
        "llm_errors",
        "llm_duration_ms",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "estimated_cost_microusd",
        "budget_exceeded",
        "created_at",
    } == set(usage.columns.keys())


def test_phase_eleven_metadata_stores_notification_destination_outside_policy_json() -> None:
    preferences = Base.metadata.tables["search_preferences"]
    email_type = preferences.columns["notification_email"].type

    assert isinstance(email_type, String)
    assert email_type.length == 320
    assert preferences.columns["notification_email"].nullable is True


def test_migration_filename_contains_date_revision_and_slug() -> None:
    migration_files = tuple(sorted((_PROJECT_ROOT / "migrations" / "versions").glob("*.py")))

    assert migration_files
    for migration_file in migration_files:
        match = _MIGRATION_NAME.fullmatch(migration_file.name)
        assert match is not None
        revision = match.group("revision")
        assert f'revision: str = "{revision}"' in migration_file.read_text()


def test_expected_database_schema_revision_matches_alembic_head() -> None:
    alembic_config = Config(str(_PROJECT_ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(alembic_config)

    assert script.get_current_head() == DATABASE_SCHEMA_REVISION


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
        (JobObservationRepository, "list_for_job"),
        (JobFilterResultRepository, "list_for_run"),
        (JobEvaluationRepository, "list_for_job"),
        (SearchRunRepository, "get"),
        (SearchQueryRepository, "list_for_run"),
        (SearchProviderRunRepository, "list_for_run"),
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
