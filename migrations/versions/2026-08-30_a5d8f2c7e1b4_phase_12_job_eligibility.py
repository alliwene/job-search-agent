"""Persist normalized job eligibility evidence.

Revision ID: a5d8f2c7e1b4
Revises: e4b7c2d9a1f6
Create Date: 2026-08-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a5d8f2c7e1b4"
down_revision: str | None = "e4b7c2d9a1f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add provider-neutral remote and sponsorship evidence to canonical jobs."""
    op.add_column(
        "jobs",
        sa.Column(
            "eligibility_data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Remove canonical job eligibility evidence."""
    op.drop_column("jobs", "eligibility_data")
