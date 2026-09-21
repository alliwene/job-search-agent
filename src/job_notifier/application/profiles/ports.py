"""Transport-facing profile ingestion contracts."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from job_notifier.personalization.models import PersonalizationRequest, PersonalizationResult


class Personalizer(Protocol):
    async def personalize(self, request: PersonalizationRequest) -> PersonalizationResult: ...


PersonalizationFactory = Callable[[], AbstractAsyncContextManager[Personalizer]]


class UploadedFile(Protocol):
    filename: str | None
    content_type: str | None

    async def read(self, size: int = -1) -> bytes: ...
