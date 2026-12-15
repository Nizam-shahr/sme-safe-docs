"""Settings read from environment variables (see .env.example)."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

MIN_JWT_SECRET_LENGTH = 32


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the API."""

    database_url: str
    jwt_secret: str
    jwt_expires_minutes: int


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "")
    if not value:
        raise RuntimeError(f"Set the {name} environment variable.")
    return value


def load_settings(env: Mapping[str, str]) -> Settings:
    """Build settings from an environment mapping, refusing unsafe values."""
    secret = _required(env, "JWT_SECRET")
    if len(secret) < MIN_JWT_SECRET_LENGTH:
        raise RuntimeError(f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters.")
    return Settings(
        database_url=_required(env, "DATABASE_URL"),
        jwt_secret=secret,
        jwt_expires_minutes=int(env.get("JWT_EXPIRES_MINUTES", "60")),
    )


@lru_cache
def get_settings() -> Settings:
    """Settings for this process; also a FastAPI dependency that tests can override."""
    return load_settings(os.environ)
