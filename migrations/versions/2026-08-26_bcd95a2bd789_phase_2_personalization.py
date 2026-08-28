"""Add personalization sources, profile versions, and search preferences.

Revision ID: bcd95a2bd789
Revises: f6398a917bbd
Create Date: 2026-08-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "bcd95a2bd789"
down_revision: str | None = "f6398a917bbd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the Phase 2 personalization schema."""
    op.create_table(
        "profile_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_key", sa.String(length=2_048), nullable=False),
        sa.Column("source_uri", sa.Text(), nullable=True),
        sa.Column("original_filename", sa.String(length=512), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("processing_key", sa.String(length=64), nullable=False),
        sa.Column("facts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("parser_version", sa.String(length=100), nullable=False),
        sa.Column("extractor_version", sa.String(length=100), nullable=True),
        sa.Column("prompt_version", sa.String(length=100), nullable=True),
        sa.Column("model_name", sa.String(length=200), nullable=True),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "source_type IN ('resume', 'website', 'manual')",
            name=op.f("ck_profile_sources_source_type"),
        ),
        sa.CheckConstraint(
            "(is_active AND superseded_at IS NULL) OR "
            "(NOT is_active AND superseded_at IS NOT NULL)",
            name=op.f("ck_profile_sources_active_superseded"),
        ),
        sa.CheckConstraint(
            "source_type != 'resume' OR original_filename IS NOT NULL",
            name=op.f("ck_profile_sources_resume_filename"),
        ),
        sa.CheckConstraint(
            "source_type != 'website' OR "
            "(source_uri IS NOT NULL AND fetched_at IS NOT NULL AND http_status IS NOT NULL)",
            name=op.f("ck_profile_sources_website_metadata"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_profile_sources_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_profile_sources")),
        sa.UniqueConstraint(
            "user_id",
            "processing_key",
            name="uq_profile_sources_processing_key",
        ),
    )
    op.create_index(
        "uq_profile_sources_active_slot",
        "profile_sources",
        ["user_id", "source_type", "source_key"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    op.create_table(
        "candidate_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_candidate_profiles_user_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_profiles")),
        sa.UniqueConstraint(
            "id",
            "user_id",
            name="uq_candidate_profiles_id_user_id",
        ),
        sa.UniqueConstraint("user_id", name="uq_candidate_profiles_user_id"),
    )

    op.create_table(
        "candidate_profile_versions",
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("profile_data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["profile_id", "user_id"],
            ["candidate_profiles.id", "candidate_profiles.user_id"],
            name="fk_candidate_profile_versions_profile_owner",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["candidate_profiles.id"],
            name=op.f("fk_candidate_profile_versions_profile_id"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_candidate_profile_versions_user_id"),
        ),
        sa.PrimaryKeyConstraint(
            "profile_id",
            "version",
            name=op.f("pk_candidate_profile_versions"),
        ),
        sa.UniqueConstraint(
            "user_id",
            "profile_id",
            "version",
            name="uq_candidate_profile_versions_owner_version",
        ),
    )
    op.create_index(
        "ix_candidate_profile_versions_latest",
        "candidate_profile_versions",
        ["user_id", "profile_id", "version"],
        unique=False,
    )

    op.create_table(
        "search_preferences",
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("preferences_data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["profile_id", "user_id"],
            ["candidate_profiles.id", "candidate_profiles.user_id"],
            name="fk_search_preferences_profile_owner",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["candidate_profiles.id"],
            name=op.f("fk_search_preferences_profile_id"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_search_preferences_user_id"),
        ),
        sa.PrimaryKeyConstraint("profile_id", name=op.f("pk_search_preferences")),
        sa.UniqueConstraint(
            "user_id",
            "profile_id",
            name="uq_search_preferences_owner_profile",
        ),
    )


def downgrade() -> None:
    """Remove the Phase 2 personalization schema."""
    op.drop_table("search_preferences")
    op.drop_index(
        "ix_candidate_profile_versions_latest",
        table_name="candidate_profile_versions",
    )
    op.drop_table("candidate_profile_versions")
    op.drop_table("candidate_profiles")
    op.drop_index("uq_profile_sources_active_slot", table_name="profile_sources")
    op.drop_table("profile_sources")
