"""Widen provider-controlled job fields.

Revision ID: d3f8a1c6b2e9
Revises: a5d8f2c7e1b4
Create Date: 2026-08-30
"""

import sqlalchemy as sa
from alembic import op

revision: str = "d3f8a1c6b2e9"
down_revision: str | None = "a5d8f2c7e1b4"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Remove limits from values controlled by external job providers."""
    for column_name, nullable in (
        ("external_id", True),
        ("company_name", False),
        ("title", False),
        ("location", True),
    ):
        op.alter_column(
            "jobs",
            column_name,
            existing_type=sa.String(length=500),
            type_=sa.Text(),
            existing_nullable=nullable,
        )
    op.alter_column(
        "job_observations",
        "external_id",
        existing_type=sa.String(length=500),
        type_=sa.Text(),
        existing_nullable=True,
    )


def downgrade() -> None:
    """Restore the previous bounds, failing rather than truncating oversized data."""
    op.alter_column(
        "job_observations",
        "external_id",
        existing_type=sa.Text(),
        type_=sa.String(length=500),
        existing_nullable=True,
    )
    for column_name, nullable in (
        ("location", True),
        ("title", False),
        ("company_name", False),
        ("external_id", True),
    ):
        op.alter_column(
            "jobs",
            column_name,
            existing_type=sa.Text(),
            type_=sa.String(length=500),
            existing_nullable=nullable,
        )
