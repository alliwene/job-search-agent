"""Best-effort persistence for content-free per-run LLM usage."""

from uuid import UUID

from sqlalchemy import select

from job_notifier.observability.usage import LLMUsageSnapshot
from job_notifier.persistence.database import Database
from job_notifier.persistence.orm import SearchRunRow, SearchRunUsageRow


async def persist_run_usage(
    database: Database,
    *,
    user_id: UUID,
    search_run_id: UUID,
    usage: LLMUsageSnapshot,
) -> bool:
    """Upsert usage only when the owning search run reached durable history."""
    async with database.session() as session:
        run_exists = await session.scalar(
            select(SearchRunRow.id).where(
                SearchRunRow.id == search_run_id,
                SearchRunRow.user_id == user_id,
            )
        )
        if run_exists is None:
            return False
        row = await session.get(SearchRunUsageRow, search_run_id)
        values = {
            "llm_calls": usage.calls,
            "llm_errors": usage.errors,
            "llm_duration_ms": usage.duration_ms,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "total_tokens": usage.total_tokens,
            "estimated_cost_microusd": usage.estimated_cost_microusd,
            "budget_exceeded": usage.budget_exceeded,
        }
        if row is None:
            session.add(
                SearchRunUsageRow(
                    search_run_id=search_run_id,
                    user_id=user_id,
                    **values,
                )
            )
        else:
            for field, value in values.items():
                setattr(row, field, value)
        await session.commit()
        return True


__all__ = ["persist_run_usage"]
