"""JWT access tokens carrying the user's ID and roles (HS256, short-lived)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.config import Settings

ALGORITHM = "HS256"


@dataclass(frozen=True)
class TokenClaims:
    """The verified contents of an access token."""

    user_id: int
    roles: list[str]


def create_access_token(
    user_id: int, roles: list[str], settings: Settings, now: datetime | None = None
) -> str:
    """Sign a token for `user_id` with `roles`, expiring after the configured minutes."""
    issued = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "roles": roles,
        "iat": issued,
        "exp": issued + timedelta(minutes=settings.jwt_expires_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> TokenClaims:
    """Verify signature, algorithm and expiry; raise jwt.InvalidTokenError if any fail."""
    payload = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[ALGORITHM],
        options={"require": ["sub", "roles", "iat", "exp"]},
    )
    roles = payload["roles"]
    if not isinstance(roles, list) or not all(isinstance(r, str) for r in roles):
        raise jwt.InvalidTokenError("roles claim must be a list of strings")
    return TokenClaims(user_id=int(payload["sub"]), roles=roles)
