"""SQLAlchemy mappings; never exposed as API or domain models."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(AsyncAttrs, DeclarativeBase):
    """Declarative metadata root used by Alembic."""


class UserRow(Base):
    """Foundational ownership record; personalization fields arrive in Phase 2."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class UserIdentityRow(Base):
    """Append-safe external identity mapping; email is deliberately excluded."""

    __tablename__ = "user_identities"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "issuer",
            "subject",
            name="uq_user_identities_external_subject",
        ),
        Index("ix_user_identities_user", "user_id", "provider"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    issuer: Mapped[str] = mapped_column(String(2_048), nullable=False)
    subject: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class ProfileSourceRow(Base):
    """Immutable ingestion evidence with one active record per source slot."""

    __tablename__ = "profile_sources"
    __table_args__ = (
        UniqueConstraint("user_id", "processing_key", name="uq_profile_sources_processing_key"),
        CheckConstraint(
            "source_type IN ('resume', 'website', 'manual')",
            name="ck_profile_sources_source_type",
        ),
        CheckConstraint(
            "(is_active AND superseded_at IS NULL) OR "
            "(NOT is_active AND superseded_at IS NOT NULL)",
            name="ck_profile_sources_active_superseded",
        ),
        CheckConstraint(
            "source_type != 'resume' OR original_filename IS NOT NULL",
            name="ck_profile_sources_resume_filename",
        ),
        CheckConstraint(
            "source_type != 'website' OR "
            "(source_uri IS NOT NULL AND fetched_at IS NOT NULL AND http_status IS NOT NULL)",
            name="ck_profile_sources_website_metadata",
        ),
        Index(
            "uq_profile_sources_active_slot",
            "user_id",
            "source_type",
            "source_key",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_key: Mapped[str] = mapped_column(String(2_048), nullable=False)
    source_uri: Mapped[str | None] = mapped_column(Text)
    original_filename: Mapped[str | None] = mapped_column(String(512))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_key: Mapped[str] = mapped_column(String(64), nullable=False)
    facts: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    parser_version: Mapped[str] = mapped_column(String(100), nullable=False)
    extractor_version: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(100))
    model_name: Mapped[str | None] = mapped_column(String(200))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    http_status: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CandidateProfileRow(Base):
    """Stable profile aggregate owned by one user."""

    __tablename__ = "candidate_profiles"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_candidate_profiles_user_id"),
        UniqueConstraint("id", "user_id", name="uq_candidate_profiles_id_user_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class CandidateProfileVersionRow(Base):
    """Append-only normalized profile snapshot."""

    __tablename__ = "candidate_profile_versions"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "profile_id",
            "version",
            name="uq_candidate_profile_versions_owner_version",
        ),
        ForeignKeyConstraint(
            ["profile_id", "user_id"],
            ["candidate_profiles.id", "candidate_profiles.user_id"],
            name="fk_candidate_profile_versions_profile_owner",
        ),
        Index(
            "ix_candidate_profile_versions_latest",
            "user_id",
            "profile_id",
            "version",
        ),
    )

    profile_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id"),
        primary_key=True,
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_data: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class SearchPreferencesRow(Base):
    """Current explicit next-role preferences for one profile aggregate."""

    __tablename__ = "search_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", "profile_id", name="uq_search_preferences_owner_profile"),
        ForeignKeyConstraint(
            ["profile_id", "user_id"],
            ["candidate_profiles.id", "candidate_profiles.user_id"],
            name="fk_search_preferences_profile_owner",
        ),
    )

    profile_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_profiles.id"),
        primary_key=True,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    notification_email: Mapped[str | None] = mapped_column(String(320))
    preferences_data: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ScheduleRow(Base):
    """One user-owned recurring local-time schedule with an internal dispatch lease."""

    __tablename__ = "schedules"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_schedules_id_user_id"),
        ForeignKeyConstraint(
            ["profile_id", "user_id"],
            ["candidate_profiles.id", "candidate_profiles.user_id"],
            name="fk_schedules_profile_owner",
        ),
        CheckConstraint(
            "(claim_token IS NULL AND claimed_until IS NULL) OR "
            "(claim_token IS NOT NULL AND claimed_until IS NOT NULL)",
            name="ck_schedules_claim_consistency",
        ),
        CheckConstraint(
            "NOT enabled OR next_run_at IS NOT NULL",
            name="ck_schedules_enabled_next_run",
        ),
        Index("ix_schedules_user", "user_id", "enabled"),
        Index(
            "ix_schedules_due",
            "next_run_at",
            postgresql_where=text("enabled"),
            sqlite_where=text("enabled"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    profile_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False)
    local_cron_expression: Mapped[str] = mapped_column(String(255), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_token: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class SearchRunRow(Base):
    """One durable execution summary tied to an exact profile version."""

    __tablename__ = "search_runs"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_search_runs_id_user_id"),
        ForeignKeyConstraint(
            ["user_id", "profile_id", "profile_version"],
            [
                "candidate_profile_versions.user_id",
                "candidate_profile_versions.profile_id",
                "candidate_profile_versions.version",
            ],
            name="fk_search_runs_profile_version_owner",
        ),
        CheckConstraint(
            "trigger_type IN ('manual', 'scheduled')",
            name="ck_search_runs_trigger_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'running', 'success', 'partial_success', 'failed')",
            name="ck_search_runs_status",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="ck_search_runs_completion_order",
        ),
        CheckConstraint(
            "status NOT IN ('success', 'partial_success', 'failed') OR completed_at IS NOT NULL",
            name="ck_search_runs_terminal_completion",
        ),
        CheckConstraint(
            "queries_generated >= 0 AND jobs_received >= 0 AND jobs_normalized >= 0 AND "
            "jobs_duplicate >= 0 AND jobs_filtered_out >= 0 AND jobs_scored >= 0 AND "
            "jobs_selected >= 0 AND notifications_sent >= 0",
            name="ck_search_runs_nonnegative_counts",
        ),
        Index("ix_search_runs_user_started_at", "user_id", "started_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    schedule_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    profile_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    queries_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_normalized: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_duplicate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_filtered_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_scored: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    jobs_selected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notifications_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    graph_version: Mapped[str] = mapped_column(String(100), nullable=False)
    configuration_version: Mapped[str] = mapped_column(String(100), nullable=False)
    langsmith_trace_id: Mapped[str | None] = mapped_column(String(200))
    error_code: Mapped[str | None] = mapped_column(String(100))
    error_message: Mapped[str | None] = mapped_column(Text)


class SearchRunUsageRow(Base):
    """Content-free per-run LLM usage for cost controls and production metrics."""

    __tablename__ = "search_run_usage"
    __table_args__ = (
        ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_search_run_usage_run_owner",
        ),
        CheckConstraint(
            "llm_calls >= 0 AND llm_errors >= 0 AND llm_duration_ms >= 0 AND "
            "input_tokens >= 0 AND output_tokens >= 0 AND total_tokens >= 0 AND "
            "estimated_cost_microusd >= 0",
            name="ck_search_run_usage_nonnegative",
        ),
        CheckConstraint(
            "total_tokens = input_tokens + output_tokens",
            name="ck_search_run_usage_token_total",
        ),
        CheckConstraint(
            "llm_errors <= llm_calls",
            name="ck_search_run_usage_error_count",
        ),
        Index("ix_search_run_usage_user", "user_id", "created_at"),
    )

    search_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    llm_calls: Mapped[int] = mapped_column(Integer, nullable=False)
    llm_errors: Mapped[int] = mapped_column(Integer, nullable=False)
    llm_duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_cost_microusd: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_exceeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class SearchQueryRow(Base):
    """A generated query preserved with its run ownership."""

    __tablename__ = "search_queries"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "search_run_id",
            "user_id",
            name="uq_search_queries_run_owner",
        ),
        ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_search_queries_run_owner",
        ),
        Index("ix_search_queries_run", "user_id", "search_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    terms: Mapped[str] = mapped_column(String(500), nullable=False)
    target_title: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str | None] = mapped_column(String(500))
    remote_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SearchProviderRunRow(Base):
    """Operational history for one provider/query invocation."""

    __tablename__ = "search_provider_runs"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "search_query_id",
            "search_run_id",
            "user_id",
            name="uq_search_provider_runs_query_owner",
        ),
        UniqueConstraint(
            "user_id",
            "search_run_id",
            "search_query_id",
            "provider",
            name="uq_search_provider_runs_query_provider",
        ),
        ForeignKeyConstraint(
            ["search_query_id", "search_run_id", "user_id"],
            ["search_queries.id", "search_queries.search_run_id", "search_queries.user_id"],
            name="fk_search_provider_runs_query_owner",
        ),
        CheckConstraint(
            "status IN ('success', 'failed')",
            name="ck_search_provider_runs_status",
        ),
        CheckConstraint(
            "completed_at >= started_at",
            name="ck_search_provider_runs_completion_order",
        ),
        CheckConstraint("jobs_received >= 0", name="ck_search_provider_runs_jobs_received"),
        CheckConstraint("duration_ms >= 0", name="ck_search_provider_runs_duration_ms"),
        CheckConstraint(
            "(status = 'failed' AND error_code IS NOT NULL) OR "
            "(status = 'success' AND error_code IS NULL)",
            name="ck_search_provider_runs_error_state",
        ),
        Index("ix_search_provider_runs_run", "user_id", "search_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_query_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    jobs_received: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(100))


class JobRow(Base):
    """Latest canonical representation of a job discovered by any user."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("canonical_key", name="uq_jobs_canonical_key"),
        CheckConstraint(
            "salary_min IS NULL OR salary_max IS NULL OR salary_max >= salary_min",
            name="ck_jobs_salary_order",
        ),
        CheckConstraint(
            "(salary_min IS NULL AND salary_max IS NULL) OR salary_currency IS NOT NULL",
            name="ck_jobs_salary_currency",
        ),
        CheckConstraint(
            "remote_type IS NULL OR remote_type IN ('remote', 'hybrid', 'onsite')",
            name="ck_jobs_remote_type",
        ),
        CheckConstraint(
            "employment_type IS NULL OR employment_type IN "
            "('full_time', 'part_time', 'contract', 'temporary', 'internship')",
            name="ck_jobs_employment_type",
        ),
        Index("ix_jobs_content_hash", "content_hash"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    external_id: Mapped[str | None] = mapped_column(String(500))
    external_id_is_stable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    company_name: Mapped[str] = mapped_column(String(500), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    country: Mapped[str | None] = mapped_column(String(2))
    location: Mapped[str | None] = mapped_column(String(500))
    remote_type: Mapped[str | None] = mapped_column(String(32))
    eligibility_data: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT,
        nullable=False,
        default=dict,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    salary_min: Mapped[int | None] = mapped_column(Integer)
    salary_max: Mapped[int | None] = mapped_column(Integer)
    salary_currency: Mapped[str | None] = mapped_column(String(3))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    employment_type: Mapped[str | None] = mapped_column(String(32))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_key: Mapped[str] = mapped_column(String(512), nullable=False)
    first_discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class JobObservationRow(Base):
    """Immutable discovery evidence and observed listing snapshot."""

    __tablename__ = "job_observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["provider_run_id", "search_query_id", "search_run_id", "user_id"],
            [
                "search_provider_runs.id",
                "search_provider_runs.search_query_id",
                "search_provider_runs.search_run_id",
                "search_provider_runs.user_id",
            ],
            name="fk_job_observations_provider_run_owner",
        ),
        ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name="fk_job_observations_job_id",
        ),
        UniqueConstraint(
            "user_id",
            "search_run_id",
            "search_query_id",
            "provider_run_id",
            "observed_job_id",
            name="uq_job_observations_discovery",
        ),
        CheckConstraint(
            "NOT matched_historical OR duplicate_reason IS NOT NULL",
            name="ck_job_observations_historical_duplicate",
        ),
        CheckConstraint(
            "job_id = observed_job_id OR duplicate_reason IS NOT NULL",
            name="ck_job_observations_duplicate_mapping",
        ),
        Index("ix_job_observations_user_job", "user_id", "job_id", "observed_at"),
        Index("ix_job_observations_run", "user_id", "search_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_query_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    provider_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    observed_job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(500))
    observed_url: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_job_data: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duplicate_reason: Mapped[str | None] = mapped_column(String(50))
    matched_historical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class JobFilterResultRow(Base):
    """Immutable deterministic-filter outcome for one run/job pair."""

    __tablename__ = "job_filter_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_job_filter_results_run_owner",
        ),
        ForeignKeyConstraint(["job_id"], ["jobs.id"], name="fk_job_filter_results_job_id"),
        UniqueConstraint(
            "user_id",
            "search_run_id",
            "job_id",
            name="uq_job_filter_results_run_job",
        ),
        Index("ix_job_filter_results_run", "user_id", "search_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    filtered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class JobEvaluationRow(Base):
    """Append-only semantic score and reproducibility metadata."""

    __tablename__ = "job_evaluations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_job_evaluations_run_owner",
        ),
        ForeignKeyConstraint(
            ["user_id", "profile_id", "profile_version"],
            [
                "candidate_profile_versions.user_id",
                "candidate_profile_versions.profile_id",
                "candidate_profile_versions.version",
            ],
            name="fk_job_evaluations_profile_version_owner",
        ),
        ForeignKeyConstraint(["job_id"], ["jobs.id"], name="fk_job_evaluations_job_id"),
        UniqueConstraint(
            "user_id",
            "search_run_id",
            "job_id",
            name="uq_job_evaluations_run_job",
        ),
        UniqueConstraint(
            "user_id",
            "search_run_id",
            "rank_position",
            name="uq_job_evaluations_run_rank",
        ),
        CheckConstraint("rank_position >= 1", name="ck_job_evaluations_rank"),
        CheckConstraint("total_score BETWEEN 0 AND 100", name="ck_job_evaluations_total"),
        CheckConstraint(
            "skills_score BETWEEN 0 AND 100 AND experience_score BETWEEN 0 AND 100 AND "
            "title_score BETWEEN 0 AND 100 AND seniority_score BETWEEN 0 AND 100 AND "
            "industry_score BETWEEN 0 AND 100 AND location_score BETWEEN 0 AND 100 AND "
            "compensation_score BETWEEN 0 AND 100 AND trajectory_score BETWEEN 0 AND 100",
            name="ck_job_evaluations_components",
        ),
        CheckConstraint(
            "total_score = skills_score + experience_score + title_score + "
            "seniority_score + industry_score + location_score + compensation_score + "
            "trajectory_score",
            name="ck_job_evaluations_component_total",
        ),
        CheckConstraint(
            "recommendation IN ('strong_apply', 'apply', 'consider', 'skip')",
            name="ck_job_evaluations_recommendation",
        ),
        Index("ix_job_evaluations_user_job", "user_id", "job_id", "evaluated_at"),
        Index("ix_job_evaluations_run", "user_id", "search_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    profile_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    rank_position: Mapped[int] = mapped_column(Integer, nullable=False)
    selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_score: Mapped[int] = mapped_column(Integer, nullable=False)
    skills_score: Mapped[int] = mapped_column(Integer, nullable=False)
    experience_score: Mapped[int] = mapped_column(Integer, nullable=False)
    title_score: Mapped[int] = mapped_column(Integer, nullable=False)
    seniority_score: Mapped[int] = mapped_column(Integer, nullable=False)
    industry_score: Mapped[int] = mapped_column(Integer, nullable=False)
    location_score: Mapped[int] = mapped_column(Integer, nullable=False)
    compensation_score: Mapped[int] = mapped_column(Integer, nullable=False)
    trajectory_score: Mapped[int] = mapped_column(Integer, nullable=False)
    strengths: Mapped[list[str]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    gaps: Mapped[list[str]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    missing_required_skills: Mapped[list[str]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    recommendation: Mapped[str] = mapped_column(String(32), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(100), nullable=False)
    scoring_policy_version: Mapped[str] = mapped_column(String(100), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NotificationRow(Base):
    """Durable idempotent notification intent and delivery state."""

    __tablename__ = "notifications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name="fk_notifications_run_owner",
        ),
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_notifications_user_idempotency_key",
        ),
        CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed')",
            name="ck_notifications_status",
        ),
        CheckConstraint(
            "(status = 'sent' AND provider_message_id IS NOT NULL AND error_code IS NULL "
            "AND error_message IS NULL) OR "
            "(status = 'failed' AND provider_message_id IS NULL AND error_code IS NOT NULL) OR "
            "(status IN ('pending', 'sending') AND provider_message_id IS NULL "
            "AND error_code IS NULL AND error_message IS NULL)",
            name="ck_notifications_delivery_metadata",
        ),
        Index("ix_notifications_run", "user_id", "search_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    search_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(50), nullable=False)
    destination: Mapped[str] = mapped_column(String(500), nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(500))
    error_code: Mapped[str | None] = mapped_column(String(100))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
