"""Request authentication and the per-request database role context.

`get_role_session` is the session every data endpoint must use: it puts the caller's
roles into the database transaction, and the RLS policies filter on them. The roles
come only from a verified JWT, never from the request body or the model.
"""

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth.tokens import TokenClaims, decode_access_token
from app.config import Settings, get_settings
from app.db.session import get_session

_bearer = HTTPBearer(auto_error=False)
_INVALID_TOKEN = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired token",
    headers={"WWW-Authenticate": "Bearer"},
)
# Transaction-local (the `true`): the setting ends with the transaction, so a pooled
# connection never carries one user's roles into another user's request.
_SET_ROLES = text("SELECT set_config('app.user_roles', :roles, true)")


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenClaims:
    """Verify the Bearer token; any missing, invalid or expired token is a 401."""
    if credentials is None:
        raise _INVALID_TOKEN
    try:
        claims = decode_access_token(credentials.credentials, settings)
    except jwt.InvalidTokenError:
        raise _INVALID_TOKEN from None
    # The policies split app.user_roles on commas, so a comma would forge extra roles.
    if any("," in role or not role.strip() for role in claims.roles):
        raise _INVALID_TOKEN
    return claims


def get_role_session(
    claims: Annotated[TokenClaims, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> Session:
    """A session whose transaction carries the caller's roles for RLS.

    The roles apply until the session's transaction ends; a handler that commits
    must not query again in the same request without a new role session.
    """
    session.execute(_SET_ROLES, {"roles": ",".join(claims.roles)})
    return session
