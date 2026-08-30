"""Add the per-profile notification email destination.

Revision ID: e4b7c2d9a1f6
Revises: c7e4a91b6d20
Create Date: 2026-08-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4b7c2d9a1f6"
down_revision: str | None = "c7e4a91b6d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Store a validated delivery destination separately from search policy JSON."""
    op.add_column(
        "search_preferences",
        sa.Column("notification_email", sa.String(length=320), nullable=True),
    )


def downgrade() -> None:
    """Remove the optional email destination."""
    op.drop_column("search_preferences", "notification_email")
