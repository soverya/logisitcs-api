from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import Company, User
from app.accounts.schemas import RegisterRequest
from app.core.errors import Conflict
from app.core.security import hash_password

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
