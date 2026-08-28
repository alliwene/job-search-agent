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
    preferences_data: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
