"""POST /auth/login: exchange an email and password for a JWT carrying the user's roles."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import create_access_token
from app.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_session

router = APIRouter(prefix="/auth", tags=["auth"])

# Checked when the email is unknown, so both failures take the same time and an
# attacker cannot tell which emails exist.
_UNKNOWN_USER_HASH = hash_password("placeholder for unknown users")
_LOGIN_FAILED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid email or password",
    headers={"WWW-Authenticate": "Bearer"},
)


class LoginRequest(BaseModel):
    """Credentials sent by the web app's login route."""

    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class TokenResponse(BaseModel):
    """A signed access token; the web app stores it in an httpOnly cookie."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 -- OAuth2 token type name, not a secret


@router.post("/login")
def login(
    body: LoginRequest,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Return a token for valid credentials; the same 401 for any failure."""
    email = body.email.strip().lower()
    user = session.scalars(select(User).where(User.email == email)).one_or_none()
    password_ok = verify_password(user.password_hash if user else _UNKNOWN_USER_HASH, body.password)
    if user is None or not password_ok:
        raise _LOGIN_FAILED
    return TokenResponse(access_token=create_access_token(user.id, user.roles, settings))
