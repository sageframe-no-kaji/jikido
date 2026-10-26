"""The edit session: one password, remembered per browser in a signed cookie until sign-out.

The cookie holds an HMAC of a fixed label keyed by the password, so changing the password signs
every browser out and nothing is stored on the server.
"""

import hashlib
import hmac

from fastapi import Request, Response

from jikido.config import Settings

COOKIE = "jikido_session"
LABEL = b"jikido edit session v1"
ONE_YEAR = 365 * 24 * 3600


def token(password: str) -> str:
    return hmac.new(password.encode(), LABEL, hashlib.sha256).hexdigest()


def signed_in(settings: Settings, request: Request) -> bool:
    """True when editing is on and this browser holds the session."""
    if settings.edit_password is None:
        return False
    sent = request.cookies.get(COOKIE, "")
    return hmac.compare_digest(sent.encode(), token(settings.edit_password).encode())


def password_matches(settings: Settings, sent: str) -> bool:
    if settings.edit_password is None:
        return False
    return hmac.compare_digest(sent.encode(), settings.edit_password.encode())


def sign_in(settings: Settings, request: Request, response: Response) -> None:
    assert settings.edit_password is not None  # callers check password_matches first
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(
        COOKIE,
        token(settings.edit_password),
        max_age=ONE_YEAR,
        httponly=True,
        samesite="strict",
        secure=secure,
    )


def sign_out(response: Response) -> None:
    response.delete_cookie(COOKIE, httponly=True, samesite="strict")
