from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.accounts.models import Company, User
from app.core.errors import Unauthorized
from app.core.security import decode_access_token
from app.core.session import SessionDep
from app.core.settings import SettingsDep

# auto_error=False so a missing header goes through our error shape instead of
# FastAPI's default response. The scheme still shows up in OpenAPI.
_bearer = HTTPBearer(auto_error=False, bearerFormat="JWT")


@dataclass(frozen=True)
class CurrentIdentity:
    user: User
    company: Company


async def get_current_identity(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: SessionDep,
    settings: SettingsDep,
) -> CurrentIdentity:
    """Every route that is not register, sign-in or health depends on this."""
    if credentials is None:
        raise Unauthorized("Authentication required", code="not_authenticated")
    try:
        claims = decode_access_token(
            credentials.credentials, secret=settings.jwt_secret.get_secret_value()
        )
    except jwt.ExpiredSignatureError:
        raise Unauthorized("Access token has expired", code="token_expired") from None
    except jwt.InvalidTokenError:
        raise Unauthorized("Invalid access token", code="invalid_token") from None

    # Re-read from the database so a token for a deleted account stops working.
    row = (
        await session.execute(
            select(User, Company)
            .join(Company, Company.id == User.company_id)
            .where(User.id == claims.user_id, User.company_id == claims.company_id)
        )
    ).one_or_none()
    if row is None:
        raise Unauthorized("Invalid access token", code="invalid_token")
    user, company = row
    return CurrentIdentity(user=user, company=company)


CurrentIdentityDep = Annotated[CurrentIdentity, Depends(get_current_identity)]
