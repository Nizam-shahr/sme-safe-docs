from dataclasses import replace
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.auth.tokens import create_access_token, decode_access_token
from app.config import Settings

SETTINGS = Settings(
    database_url="postgresql+psycopg://unused",
    jwt_secret="test-secret-that-is-at-least-32-characters",
    jwt_expires_minutes=60,
    pii_vault_key=bytes(32),
)


def test_token_round_trips_user_id_and_roles() -> None:
    claims = decode_access_token(create_access_token(7, ["hr", "staff"], SETTINGS), SETTINGS)
    assert claims.user_id == 7
    assert claims.roles == ["hr", "staff"]


def test_token_expires_after_the_configured_minutes() -> None:
    issued = datetime.now(UTC)
    token = create_access_token(7, ["hr"], SETTINGS, now=issued)
    payload = jwt.decode(token, SETTINGS.jwt_secret, algorithms=["HS256"])
    assert payload["exp"] - payload["iat"] == 60 * 60


def test_expired_token_is_rejected() -> None:
    long_ago = datetime.now(UTC) - timedelta(minutes=61)
    token = create_access_token(7, ["hr"], SETTINGS, now=long_ago)
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token, SETTINGS)


def test_token_signed_with_another_secret_is_rejected() -> None:
    other = replace(SETTINGS, jwt_secret="another-secret-that-is-32-characters-long")
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(create_access_token(7, ["hr"], other), SETTINGS)


def test_tampered_roles_are_rejected() -> None:
    header, _payload, signature = create_access_token(7, ["hr"], SETTINGS).split(".")
    forged_payload = jwt.utils.base64url_encode(b'{"sub":"7","roles":["finance"]}').decode()
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(f"{header}.{forged_payload}.{signature}", SETTINGS)


def test_unsigned_token_is_rejected() -> None:
    unsigned = jwt.encode(
        {"sub": "7", "roles": ["finance"], "exp": datetime.now(UTC) + timedelta(hours=1)},
        key="",  # PyJWT's "none" algorithm treats an empty key as no key
        algorithm="none",
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(unsigned, SETTINGS)


def test_token_without_expiry_is_rejected() -> None:
    no_exp = jwt.encode({"sub": "7", "roles": ["hr"]}, SETTINGS.jwt_secret, algorithm="HS256")
    with pytest.raises(jwt.MissingRequiredClaimError):
        decode_access_token(no_exp, SETTINGS)


def test_token_with_malformed_roles_is_rejected() -> None:
    now = datetime.now(UTC)
    bad = jwt.encode(
        {"sub": "7", "roles": "finance", "iat": now, "exp": now + timedelta(hours=1)},
        SETTINGS.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(bad, SETTINGS)
