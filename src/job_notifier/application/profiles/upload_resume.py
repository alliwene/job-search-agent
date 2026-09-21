"""Resume profile-ingestion use case."""

from dataclasses import dataclass

from job_notifier.application.principal import user_id
from job_notifier.application.profiles.ports import PersonalizationFactory, UploadedFile
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.exceptions import ResumeFilenameRequiredError, ResumeTooLargeError
from job_notifier.personalization.models import (
    PersonalizationRequest,
    PersonalizationResult,
    ResumeUpload,
)


@dataclass(slots=True)
class UploadResume:
    personalization_factory: PersonalizationFactory
    max_bytes: int

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        file: UploadedFile,
    ) -> PersonalizationResult:
        content = await file.read(self.max_bytes + 1)
        if len(content) > self.max_bytes:
            raise ResumeTooLargeError("file too large")
        if not file.filename:
            raise ResumeFilenameRequiredError("resume filename is required")
        async with self.personalization_factory() as service:
            return await service.personalize(
                PersonalizationRequest(
                    user_id=user_id(principal),
                    resume=ResumeUpload(
                        filename=file.filename,
                        content=content,
                        content_type=file.content_type,
                    ),
                )
            )
