"""Process readiness use case."""

from dataclasses import dataclass
from typing import Protocol

from job_notifier.domain.operations import Readiness as HealthStatus
from job_notifier.exceptions import ReadinessUnavailableError


class HealthChecker(Protocol):
    async def readiness(self) -> HealthStatus: ...


@dataclass(frozen=True, slots=True)
class ReadinessResult:
    status: str
    database: bool
    migrations: bool


@dataclass(slots=True)
class Readiness:
    health: HealthChecker | None

    async def execute(self) -> ReadinessResult:
        if self.health is None:
            raise ReadinessUnavailableError(database=False, migrations=False)
        result = await self.health.readiness()
        if not result.ready:
            raise ReadinessUnavailableError(
                database=result.database,
                migrations=result.migrations,
            )
        return ReadinessResult(
            status="ready",
            database=result.database,
            migrations=result.migrations,
        )
