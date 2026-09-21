"""Protected metrics rendering use case."""

import hmac
from dataclasses import dataclass
from typing import Protocol

from job_notifier.exceptions import MonitoringAuthenticationError, MonitoringNotFoundError


class MetricsReader(Protocol):
    async def render(self) -> str: ...


@dataclass(slots=True)
class Metrics:
    enabled: bool
    api_key: str | None
    reader: MetricsReader | None

    async def execute(self, *, authorization: str | None) -> str:
        if not self.enabled or self.api_key is None or self.reader is None:
            raise MonitoringNotFoundError("not found")
        scheme, _, supplied = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(supplied, self.api_key):
            raise MonitoringAuthenticationError("invalid or missing monitoring token")
        return await self.reader.render()
