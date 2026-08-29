"""Add complete search, evaluation, and notification history.

Revision ID: 7a1e4c9d2b80
Revises: bcd95a2bd789
Create Date: 2026-08-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7a1e4c9d2b80"
down_revision: str | None = "bcd95a2bd789"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the Phase 5 append-only business-history schema."""
    op.create_table(
        "search_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_id", sa.Uuid(), nullable=True),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("trigger_type", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("queries_generated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("jobs_received", sa.Integer(), server_default="0", nullable=False),
        sa.Column("jobs_normalized", sa.Integer(), server_default="0", nullable=False),
        sa.Column("jobs_duplicate", sa.Integer(), server_default="0", nullable=False),
        sa.Column("jobs_filtered_out", sa.Integer(), server_default="0", nullable=False),
        sa.Column("jobs_scored", sa.Integer(), server_default="0", nullable=False),
        sa.Column("jobs_selected", sa.Integer(), server_default="0", nullable=False),
        sa.Column("notifications_sent", sa.Integer(), server_default="0", nullable=False),
        sa.Column("graph_version", sa.String(length=100), nullable=False),
        sa.Column("configuration_version", sa.String(length=100), nullable=False),
        sa.Column("langsmith_trace_id", sa.String(length=200), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "trigger_type IN ('manual', 'scheduled')",
            name="ck_search_runs_trigger_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'success', 'partial_success', 'failed')",
            name="ck_search_runs_status",
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="ck_search_runs_completion_order",
        ),
        sa.CheckConstraint(
            "status NOT IN ('success', 'partial_success', 'failed') OR completed_at IS NOT NULL",
            name="ck_search_runs_terminal_completion",
        ),
        sa.CheckConstraint(
            "queries_generated >= 0 AND jobs_received >= 0 AND jobs_normalized >= 0 AND "
            "jobs_duplicate >= 0 AND jobs_filtered_out >= 0 AND jobs_scored >= 0 AND "
            "jobs_selected >= 0 AND notifications_sent >= 0",
            name="ck_search_runs_nonnegative_counts",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "profile_id", "profile_version"],
            [
                "candidate_profile_versions.user_id",
                "candidate_profile_versions.profile_id",
                "candidate_profile_versions.version",
            ],
            name="fk_search_runs_profile_version_owner",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_runs")),
        sa.UniqueConstraint("id", "user_id", name="uq_search_runs_id_user_id"),
    )
    op.create_index(
        "ix_search_runs_user_started_at",
        "search_runs",
        ["user_id", "started_at"],
        unique=False,
    )

    op.create_table(
        "search_queries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("search_run_id", sa.Uuid(), nullable=False),
        sa.Column("terms", sa.String(length=500), nullable=False),
        sa.Column("target_title", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=500), nullable=True),
        sa.Column("remote_only", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_search_queries_run_owner",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_queries")),
        sa.UniqueConstraint(
            "id",
            "search_run_id",
            "user_id",
            name="uq_search_queries_run_owner",
        ),
    )
    op.create_index(
        "ix_search_queries_run",
        "search_queries",
        ["user_id", "search_run_id"],
        unique=False,
    )

    op.create_table(
        "search_provider_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("search_run_id", sa.Uuid(), nullable=False),
        sa.Column("search_query_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("jobs_received", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.CheckConstraint(
            "status IN ('success', 'failed')",
            name="ck_search_provider_runs_status",
        ),
        sa.CheckConstraint(
            "completed_at >= started_at",
            name="ck_search_provider_runs_completion_order",
        ),
        sa.CheckConstraint(
            "jobs_received >= 0",
            name="ck_search_provider_runs_jobs_received",
        ),
        sa.CheckConstraint("duration_ms >= 0", name="ck_search_provider_runs_duration_ms"),
        sa.CheckConstraint(
            "(status = 'failed' AND error_code IS NOT NULL) OR "
            "(status = 'success' AND error_code IS NULL)",
            name="ck_search_provider_runs_error_state",
        ),
        sa.ForeignKeyConstraint(
            ["search_query_id", "search_run_id", "user_id"],
            ["search_queries.id", "search_queries.search_run_id", "search_queries.user_id"],
            name="fk_search_provider_runs_query_owner",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_provider_runs")),
        sa.UniqueConstraint(
            "id",
            "search_query_id",
            "search_run_id",
            "user_id",
            name="uq_search_provider_runs_query_owner",
        ),
        sa.UniqueConstraint(
            "user_id",
            "search_run_id",
            "search_query_id",
            "provider",
            name="uq_search_provider_runs_query_provider",
        ),
    )
    op.create_index(
        "ix_search_provider_runs_run",
        "search_provider_runs",
        ["user_id", "search_run_id"],
        unique=False,
    )

    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=500), nullable=True),
        sa.Column("external_id_is_stable", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("company_name", sa.String(length=500), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("location", sa.String(length=500), nullable=True),
        sa.Column("remote_type", sa.String(length=32), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("salary_min", sa.Integer(), nullable=True),
        sa.Column("salary_max", sa.Integer(), nullable=True),
        sa.Column("salary_currency", sa.String(length=3), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("employment_type", sa.String(length=32), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("canonical_key", sa.String(length=512), nullable=False),
        sa.Column("first_discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "salary_min IS NULL OR salary_max IS NULL OR salary_max >= salary_min",
            name="ck_jobs_salary_order",
        ),
        sa.CheckConstraint(
            "(salary_min IS NULL AND salary_max IS NULL) OR salary_currency IS NOT NULL",
            name="ck_jobs_salary_currency",
        ),
        sa.CheckConstraint(
            "remote_type IS NULL OR remote_type IN ('remote', 'hybrid', 'onsite')",
            name="ck_jobs_remote_type",
        ),
        sa.CheckConstraint(
            "employment_type IS NULL OR employment_type IN "
            "('full_time', 'part_time', 'contract', 'temporary', 'internship')",
            name="ck_jobs_employment_type",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
        sa.UniqueConstraint("canonical_key", name="uq_jobs_canonical_key"),
    )
    op.create_index("ix_jobs_content_hash", "jobs", ["content_hash"], unique=False)

    op.create_table(
        "job_observations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("search_run_id", sa.Uuid(), nullable=False),
        sa.Column("search_query_id", sa.Uuid(), nullable=False),
        sa.Column("provider_run_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("observed_job_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=False),
        sa.Column("external_id", sa.String(length=500), nullable=True),
        sa.Column("observed_url", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "observed_job_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duplicate_reason", sa.String(length=50), nullable=True),
        sa.Column("matched_historical", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint(
            "NOT matched_historical OR duplicate_reason IS NOT NULL",
            name="ck_job_observations_historical_duplicate",
        ),
        sa.CheckConstraint(
            "job_id = observed_job_id OR duplicate_reason IS NOT NULL",
            name="ck_job_observations_duplicate_mapping",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name="fk_job_observations_job_id",
        ),
        sa.ForeignKeyConstraint(
            ["provider_run_id", "search_query_id", "search_run_id", "user_id"],
            [
                "search_provider_runs.id",
                "search_provider_runs.search_query_id",
                "search_provider_runs.search_run_id",
                "search_provider_runs.user_id",
            ],
            name="fk_job_observations_provider_run_owner",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_observations")),
        sa.UniqueConstraint(
            "user_id",
            "search_run_id",
            "search_query_id",
            "provider_run_id",
            "observed_job_id",
            name="uq_job_observations_discovery",
        ),
    )
    op.create_index(
        "ix_job_observations_user_job",
        "job_observations",
        ["user_id", "job_id", "observed_at"],
        unique=False,
    )
    op.create_index(
        "ix_job_observations_run",
        "job_observations",
        ["user_id", "search_run_id"],
        unique=False,
    )

    op.create_table(
        "job_filter_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("search_run_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("filtered_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name="fk_job_filter_results_job_id",
        ),
        sa.ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_job_filter_results_run_owner",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_filter_results")),
        sa.UniqueConstraint(
            "user_id",
            "search_run_id",
            "job_id",
            name="uq_job_filter_results_run_job",
        ),
    )
    op.create_index(
        "ix_job_filter_results_run",
        "job_filter_results",
        ["user_id", "search_run_id"],
        unique=False,
    )

    op.create_table(
        "job_evaluations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("search_run_id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("rank_position", sa.Integer(), nullable=False),
        sa.Column("selected", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("total_score", sa.Integer(), nullable=False),
        sa.Column("skills_score", sa.Integer(), nullable=False),
        sa.Column("experience_score", sa.Integer(), nullable=False),
        sa.Column("title_score", sa.Integer(), nullable=False),
        sa.Column("seniority_score", sa.Integer(), nullable=False),
        sa.Column("industry_score", sa.Integer(), nullable=False),
        sa.Column("location_score", sa.Integer(), nullable=False),
        sa.Column("compensation_score", sa.Integer(), nullable=False),
        sa.Column("trajectory_score", sa.Integer(), nullable=False),
        sa.Column("strengths", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("gaps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "missing_required_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("recommendation", sa.String(length=32), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("model_name", sa.String(length=200), nullable=False),
        sa.Column("prompt_version", sa.String(length=100), nullable=False),
        sa.Column("scoring_policy_version", sa.String(length=100), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "total_score BETWEEN 0 AND 100",
            name="ck_job_evaluations_total",
        ),
        sa.CheckConstraint("rank_position >= 1", name="ck_job_evaluations_rank"),
        sa.CheckConstraint(
            "skills_score BETWEEN 0 AND 100 AND experience_score BETWEEN 0 AND 100 AND "
            "title_score BETWEEN 0 AND 100 AND seniority_score BETWEEN 0 AND 100 AND "
            "industry_score BETWEEN 0 AND 100 AND location_score BETWEEN 0 AND 100 AND "
            "compensation_score BETWEEN 0 AND 100 AND trajectory_score BETWEEN 0 AND 100",
            name="ck_job_evaluations_components",
        ),
        sa.CheckConstraint(
            "total_score = skills_score + experience_score + title_score + "
            "seniority_score + industry_score + location_score + compensation_score + "
            "trajectory_score",
            name="ck_job_evaluations_component_total",
        ),
        sa.CheckConstraint(
            "recommendation IN ('strong_apply', 'apply', 'consider', 'skip')",
            name="ck_job_evaluations_recommendation",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name="fk_job_evaluations_job_id",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "profile_id", "profile_version"],
            [
                "candidate_profile_versions.user_id",
                "candidate_profile_versions.profile_id",
                "candidate_profile_versions.version",
            ],
            name="fk_job_evaluations_profile_version_owner",
        ),
        sa.ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_job_evaluations_run_owner",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_evaluations")),
        sa.UniqueConstraint(
            "user_id",
            "search_run_id",
            "job_id",
            name="uq_job_evaluations_run_job",
        ),
        sa.UniqueConstraint(
            "user_id",
            "search_run_id",
            "rank_position",
            name="uq_job_evaluations_run_rank",
        ),
    )
    op.create_index(
        "ix_job_evaluations_user_job",
        "job_evaluations",
        ["user_id", "job_id", "evaluated_at"],
        unique=False,
    )
    op.create_index(
        "ix_job_evaluations_run",
        "job_evaluations",
        ["user_id", "search_run_id"],
        unique=False,
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("search_run_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=50), nullable=False),
        sa.Column("destination", sa.String(length=500), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=512), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider_message_id", sa.String(length=500), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed')",
            name="ck_notifications_status",
        ),
        sa.CheckConstraint(
            "(status = 'sent' AND provider_message_id IS NOT NULL AND error_code IS NULL "
            "AND error_message IS NULL) OR "
            "(status = 'failed' AND provider_message_id IS NULL AND error_code IS NOT NULL) OR "
            "(status IN ('pending', 'sending') AND provider_message_id IS NULL "
            "AND error_code IS NULL AND error_message IS NULL)",
            name="ck_notifications_delivery_metadata",
        ),
        sa.ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_notifications_run_owner",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_notifications_user_idempotency_key",
        ),
    )
    op.create_index(
        "ix_notifications_run",
        "notifications",
        ["user_id", "search_run_id"],
        unique=False,
    )


def downgrade() -> None:
    """Remove the Phase 5 business-history schema."""
    op.drop_index("ix_notifications_run", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_job_evaluations_run", table_name="job_evaluations")
    op.drop_index("ix_job_evaluations_user_job", table_name="job_evaluations")
    op.drop_table("job_evaluations")
    op.drop_index("ix_job_filter_results_run", table_name="job_filter_results")
    op.drop_table("job_filter_results")
    op.drop_index("ix_job_observations_run", table_name="job_observations")
    op.drop_index("ix_job_observations_user_job", table_name="job_observations")
    op.drop_table("job_observations")
    op.drop_index("ix_jobs_content_hash", table_name="jobs")
    op.drop_table("jobs")
    op.drop_index("ix_search_provider_runs_run", table_name="search_provider_runs")
    op.drop_table("search_provider_runs")
    op.drop_index("ix_search_queries_run", table_name="search_queries")
    op.drop_table("search_queries")
    op.drop_index("ix_search_runs_user_started_at", table_name="search_runs")
    op.drop_table("search_runs")
