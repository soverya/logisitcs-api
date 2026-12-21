import asyncio
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

JWT_ALGORITHM = "HS256"

_hasher = PasswordHasher()
# Verified against when an email is unknown, so unknown-email and wrong-password
# sign-ins take the same time and give no hint which one happened.
DUMMY_PASSWORD_HASH = _hasher.hash("not-a-real-password")


def _hash_sync(password: str) -> str:
    return _hasher.hash(password)


def _verify_sync(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def hash_password(password: str) -> str:
    """Argon2 is deliberately slow and CPU-bound, so it runs in a worker thread
    instead of blocking the event loop (and every other request)."""
    return await asyncio.to_thread(_hash_sync, password)


async def verify_password(password_hash: str, password: str) -> bool:
    return await asyncio.to_thread(_verify_sync, password_hash, password)


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    company_id: uuid.UUID


def create_access_token(
    *,
    user_id: uuid.UUID,
    company_id: uuid.UUID,
    secret: str,
    ttl: timedelta,
    now: datetime | None = None,
) -> tuple[str, datetime]:
    """Return a signed token and the moment it expires."""
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + ttl
    claims = {
        "sub": str(user_id),
        "cid": str(company_id),
        "iat": issued_at,
        "exp": expires_at,
    }
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM), expires_at


def decode_access_token(token: str, *, secret: str) -> TokenClaims:
    """Validate signature and expiry. Raises jwt.InvalidTokenError for any problem."""
    claims = jwt.decode(
        token,
        secret,
        algorithms=[JWT_ALGORITHM],
        options={"require": ["exp", "sub", "cid"]},
    )
    try:
        return TokenClaims(user_id=uuid.UUID(claims["sub"]), company_id=uuid.UUID(claims["cid"]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise jwt.InvalidTokenError("Malformed identity claims") from exc


def new_refresh_token() -> str:
    """A random refresh token for the cookie: 256 bits, URL-safe."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """What the database stores. The token is random, not a password, so a fast hash is
    enough: nobody can guess a 256-bit value from its SHA-256."""
    return hashlib.sha256(token.encode()).hexdigest()
