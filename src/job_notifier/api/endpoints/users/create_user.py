"""Administrative user-creation endpoint."""

from fastapi import APIRouter, status

from job_notifier.api.endpoints.dependencies import Administrator, CreateUserUseCase
from job_notifier.api.schemas import AdminUserCreateRequest, UserResponse

router = APIRouter()


@router.post("/admin/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def handle(
    request: AdminUserCreateRequest,
    principal: Administrator,
    use_case: CreateUserUseCase,
) -> object:
    return await use_case.execute(
        principal=principal,
        subject=request.subject,
        is_active=request.is_active,
    )
