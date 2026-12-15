from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import Company, User
from app.accounts.schemas import LoginRequest, RegisterRequest, TokenResponse
from app.core.errors import Conflict, Unauthorized
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    hash_password,
    verify_password,
)
from app.core.settings import Settings

EMAIL_TAKEN = "email_already_registered"


async def register_company(session: AsyncSession, data: RegisterRequest) -> tuple[Company, User]:
    # Hash before touching the database so no transaction is held open meanwhile.
    password_hash = await hash_password(data.password)

    company = Company(name=data.company_name, country=data.country)
    session.add(company)
    await session.flush()
    user = User(company_id=company.id, email=data.email, password_hash=password_hash)
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        # The unique constraint decides, so two simultaneous sign-ups cannot both win.
        if "uq_users_email" in str(exc.orig):
            raise Conflict("An account with this email already exists.", code=EMAIL_TAKEN) from exc
        raise
    return company, user


async def sign_in(session: AsyncSession, settings: Settings, data: LoginRequest) -> TokenResponse:
    user = await session.scalar(select(User).where(User.email == data.email))
    # Always verify, against a dummy hash when the email is unknown, so both
    # failures cost the same and return the same error.
    password_ok = await verify_password(
        user.password_hash if user else DUMMY_PASSWORD_HASH, data.password
    )
    if user is None or not password_ok:
        raise Unauthorized("Invalid email or password.", code="invalid_credentials")

    ttl = timedelta(minutes=settings.access_token_minutes)
    token, expires_at = create_access_token(
        user_id=user.id,
        company_id=user.company_id,
        secret=settings.jwt_secret.get_secret_value(),
        ttl=ttl,
        now=datetime.now(UTC),
    )
    return TokenResponse(
        access_token=token, expires_at=expires_at, expires_in=int(ttl.total_seconds())
    )
