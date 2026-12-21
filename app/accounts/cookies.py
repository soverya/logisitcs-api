"""The refresh-token cookie (design decisions 6 and 15)."""

from fastapi import Response

REFRESH_COOKIE = "refresh_token"
# Sent only to the auth endpoints that need it, never with ordinary API requests.
REFRESH_COOKIE_PATH = "/api/v1/auth"


def set_refresh_cookie(response: Response, token: str, *, max_age: int) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        httponly=True,  # page scripts cannot read it
        secure=True,
        samesite="lax",
    )
