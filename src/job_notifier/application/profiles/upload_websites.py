"""Website profile-ingestion use case."""

from dataclasses import dataclass

from job_notifier.application.principal import user_id
from job_notifier.application.profiles.ports import PersonalizationFactory
from job_notifier.domain.users import AuthenticatedPrincipal
from job_notifier.personalization.models import PersonalizationRequest, PersonalizationResult


@dataclass(slots=True)
class UploadWebsites:
    personalization_factory: PersonalizationFactory

    async def execute(
        self,
        *,
        principal: AuthenticatedPrincipal,
        website_urls: tuple[str, ...],
    ) -> PersonalizationResult:
        async with self.personalization_factory() as service:
            return await service.personalize(
                PersonalizationRequest(
                    user_id=user_id(principal),
                    website_urls=website_urls,
                )
            )
