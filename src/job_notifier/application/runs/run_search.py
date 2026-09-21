"""Run a manual search for the authenticated user."""

from dataclasses import dataclass
from uuid import UUID

from job_notifier.application.principal import user_id
from job_notifier.application.runs.ports import ManualRunner
from job_notifier.domain.users import AuthenticatedPrincipal


@dataclass(frozen=True, slots=True)
class ManualRunResult:
    search_run_id: UUID
    status: str


@dataclass(slots=True)
class RunSearch:
    runner: ManualRunner

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        request: object | None = None,
    ) -> ManualRunResult:
        del request
        result = await self.runner.run_now(user_id=user_id(principal))
        workflow_status = result.state.get("status", "unknown")
        value = getattr(workflow_status, "value", workflow_status)
        return ManualRunResult(search_run_id=result.search_run_id, status=str(value))
