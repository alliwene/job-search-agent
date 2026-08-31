"""Privacy-safe nested traces for internal workflow stages."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from langsmith import trace

from job_notifier.observability.privacy import safe_workflow_stage_payload


@dataclass(slots=True)
class WorkflowStageTrace:
    """Complete one stage trace with an explicitly allowlisted summary."""

    _run: Any
    _output_schema: str
    _completed: bool = False

    def add_outputs(self, **values: object) -> None:
        """Attach the stage result once, dropping fields outside its safe schema."""
        if self._completed:
            raise RuntimeError("workflow stage trace outputs were already recorded")
        self._run.add_outputs(safe_workflow_stage_payload(self._output_schema, values))
        self._completed = True


@asynccontextmanager
async def trace_workflow_stage(
    name: str,
    *,
    input_schema: str,
    output_schema: str,
    inputs: dict[str, object],
) -> AsyncIterator[WorkflowStageTrace]:
    """Trace a graph stage without exporting serialized graph state or domain content."""
    async with trace(
        name,
        run_type="tool",
        inputs=safe_workflow_stage_payload(input_schema, inputs),
        exceptions_to_handle=(Exception,),
    ) as run:
        stage = WorkflowStageTrace(run, output_schema)
        try:
            yield stage
        except Exception:
            if not stage._completed:
                stage.add_outputs(status="failed", error_code="unhandled_stage_error")
            run.end(error=f"{name} failed")
            raise
        finally:
            if not stage._completed:
                stage.add_outputs(status="unknown")
