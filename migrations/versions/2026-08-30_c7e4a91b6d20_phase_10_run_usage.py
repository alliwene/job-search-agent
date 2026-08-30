"""Add content-free per-run LLM usage metrics.

Revision ID: c7e4a91b6d20
Revises: 91b7e3c5d2a4
Create Date: 2026-08-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e4a91b6d20"
down_revision: str | None = "91b7e3c5d2a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create one immutable-content usage summary per durable search run."""
    op.create_table(
        "search_run_usage",
        sa.Column("search_run_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("llm_calls", sa.Integer(), nullable=False),
        sa.Column("llm_errors", sa.Integer(), nullable=False),
        sa.Column("llm_duration_ms", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_microusd", sa.Integer(), nullable=False),
        sa.Column("budget_exceeded", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "llm_calls >= 0 AND llm_errors >= 0 AND llm_duration_ms >= 0 AND "
            "input_tokens >= 0 AND output_tokens >= 0 AND total_tokens >= 0 AND "
            "estimated_cost_microusd >= 0",
            name=op.f("ck_search_run_usage_nonnegative"),
        ),
        sa.CheckConstraint(
            "total_tokens = input_tokens + output_tokens",
            name=op.f("ck_search_run_usage_token_total"),
        ),
        sa.CheckConstraint(
            "llm_errors <= llm_calls",
            name=op.f("ck_search_run_usage_error_count"),
        ),
        sa.ForeignKeyConstraint(
            ["search_run_id", "user_id"],
            ["search_runs.id", "search_runs.user_id"],
            name=op.f("fk_search_run_usage_run_owner"),
        ),
        sa.PrimaryKeyConstraint("search_run_id", name=op.f("pk_search_run_usage")),
    )
    op.create_index(
        "ix_search_run_usage_user",
        "search_run_usage",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    """Remove per-run LLM usage summaries."""
    op.drop_index("ix_search_run_usage_user", table_name="search_run_usage")
    op.drop_table("search_run_usage")
