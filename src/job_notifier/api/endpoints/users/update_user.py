"""Administrative user-update endpoint."""

from uuid import UUID

from fastapi import APIRouter

from job_notifier.api.endpoints.dependencies import Administrator, UpdateUserUseCase
from job_notifier.api.schemas import AdminUserUpdateRequest, UserResponse

router = APIRouter()


@router.patch("/admin/users/{user_id}", response_model=UserResponse)
async def handle(
    user_id: UUID,
    request: AdminUserUpdateRequest,
    principal: Administrator,
    use_case: UpdateUserUseCase,
) -> object:
    return await use_case.execute(
        principal=principal,
        user_id=user_id,
        is_active=request.is_active,
    )
