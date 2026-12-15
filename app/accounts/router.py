from fastapi import APIRouter, status

from app.accounts import service
from app.accounts.schemas import CompanyOut, RegisterRequest, RegisterResponse, UserOut
from app.core.session import SessionDep

router = APIRouter(prefix="/auth", tags=["accounts"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(data: RegisterRequest, session: SessionDep) -> RegisterResponse:
    company, user = await service.register_company(session, data)
    return RegisterResponse(
        company=CompanyOut.model_validate(company), user=UserOut.model_validate(user)
    )
