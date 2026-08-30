"""Add external identity mappings for authenticated API users.

Revision ID: 91b7e3c5d2a4
Revises: 8c2f1d4e6a90
Create Date: 2026-08-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "91b7e3c5d2a4"
down_revision: str | None = "8c2f1d4e6a90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create append-safe mappings from provider subjects to internal users."""
    op.create_table(
        "user_identities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("issuer", sa.String(length=2_048), nullable=False),
        sa.Column("subject", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_identities_user_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_identities")),
        sa.UniqueConstraint(
            "provider",
            "issuer",
            "subject",
            name="uq_user_identities_external_subject",
        ),
    )
    op.create_index(
        "ix_user_identities_user",
        "user_identities",
        ["user_id", "provider"],
    )


def downgrade() -> None:
    """Remove external identity mappings."""
    op.drop_index("ix_user_identities_user", table_name="user_identities")
    op.drop_table("user_identities")
