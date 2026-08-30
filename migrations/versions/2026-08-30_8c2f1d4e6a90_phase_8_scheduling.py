"""Add timezone-aware schedules and dispatch leases.

Revision ID: 8c2f1d4e6a90
Revises: 7a1e4c9d2b80
Create Date: 2026-08-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8c2f1d4e6a90"
down_revision: str | None = "7a1e4c9d2b80"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create user-owned recurring schedules with recoverable dispatch claims."""
    op.create_table(
        "schedules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("timezone", sa.String(length=100), nullable=False),
        sa.Column("local_cron_expression", sa.String(length=255), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        sa.Column("claimed_until", sa.DateTime(timezone=True), nullable=True),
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
            "(claim_token IS NULL AND claimed_until IS NULL) OR "
            "(claim_token IS NOT NULL AND claimed_until IS NOT NULL)",
            name=op.f("ck_schedules_claim_consistency"),
        ),
        sa.CheckConstraint(
            "NOT enabled OR next_run_at IS NOT NULL",
            name=op.f("ck_schedules_enabled_next_run"),
        ),
        sa.ForeignKeyConstraint(
            ["profile_id", "user_id"],
            ["candidate_profiles.id", "candidate_profiles.user_id"],
            name="fk_schedules_profile_owner",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_schedules_user_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_schedules")),
        sa.UniqueConstraint("id", "user_id", name="uq_schedules_id_user_id"),
    )
    op.create_index("ix_schedules_user", "schedules", ["user_id", "enabled"])
    op.create_index(
        "ix_schedules_due",
        "schedules",
        ["next_run_at"],
        unique=False,
        postgresql_where=sa.text("enabled"),
    )


def downgrade() -> None:
    """Remove schedule state and dispatch leases."""
    op.drop_index("ix_schedules_due", table_name="schedules")
    op.drop_index("ix_schedules_user", table_name="schedules")
    op.drop_table("schedules")
