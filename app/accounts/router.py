from fastapi import APIRouter, status

from app.accounts import service
from app.accounts.dependencies import CurrentIdentityDep
from app.accounts.schemas import (
    CompanyOut,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserOut,
)
from app.core.errors import error_responses
from app.core.session import SessionDep
from app.core.settings import SettingsDep

router = APIRouter(prefix="/auth", tags=["accounts"])
me_router = APIRouter(tags=["accounts"], responses=error_responses(401))


@me_router.get("/me")
async def read_me(identity: CurrentIdentityDep) -> MeResponse:
    return MeResponse(
        company=CompanyOut.model_validate(identity.company),
        user=UserOut.model_validate(identity.user),
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, responses=error_responses(409, 422))
async def register(data: RegisterRequest, session: SessionDep) -> RegisterResponse:
    company, user = await service.register_company(session, data)
    return RegisterResponse(
        company=CompanyOut.model_validate(company), user=UserOut.model_validate(user)
    )


@router.post("/token", responses=error_responses(401, 422))
async def sign_in(data: LoginRequest, session: SessionDep, settings: SettingsDep) -> TokenResponse:
    return await service.sign_in(session, settings, data)
