"""GET /me: the signed-in user, as the token and the database describe them."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, get_role_session
from app.auth.tokens import TokenClaims
from app.db.models import User

router = APIRouter(tags=["auth"])


class MeResponse(BaseModel):
    """Who is signed in; `roles` are the ones this token's requests run with."""

    user_id: int
    email: str
    roles: list[str]


@router.get("/me")
def me(
    claims: Annotated[TokenClaims, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_role_session)],
) -> MeResponse:
    """Return the caller's identity; 401 if the user no longer exists."""
    user = session.get(User, claims.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return MeResponse(user_id=user.id, email=user.email, roles=claims.roles)
