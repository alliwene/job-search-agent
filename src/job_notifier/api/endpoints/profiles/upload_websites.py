"""Website-ingestion endpoint."""

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import ProfileWriter, UploadWebsitesUseCase
from job_notifier.api.schemas import ProfileUpdateResponse, WebsitesRequest

router = APIRouter()


@router.post("/me/websites", response_model=ProfileUpdateResponse)
async def handle(
    request: WebsitesRequest,
    principal: ProfileWriter,
    use_case: UploadWebsitesUseCase,
) -> object:
    return await use_case.execute(
        principal=principal,
        website_urls=request.website_urls,
    )
