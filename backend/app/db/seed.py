"""Seed one demo user per role for the fictional Brindley Bakeries Ltd.

Runs as the owner role (MIGRATIONS_DATABASE_URL), since the API's role cannot write
users. All demo users share SEED_DEMO_PASSWORD, which is never stored in the repo:

    python -m app.db.seed
"""

import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.dialects.postgresql import insert

from app.auth.passwords import hash_password
from app.db.models import User

DEMO_USERS: list[tuple[str, list[str]]] = [
    ("staff@brindley.example", ["staff"]),
    ("hr@brindley.example", ["hr"]),
    ("finance@brindley.example", ["finance"]),
    ("management@brindley.example", ["management"]),
]
MIN_DEMO_PASSWORD_LENGTH = 12


def seed_demo_users(engine: Engine, password: str) -> None:
    """Create the demo users, or reset their password and roles if they exist."""
    with engine.begin() as conn:
        for email, roles in DEMO_USERS:
            statement = insert(User).values(
                email=email, password_hash=hash_password(password), roles=roles
            )
            conn.execute(
                statement.on_conflict_do_update(
                    index_elements=[User.email],
                    set_={
                        "password_hash": statement.excluded.password_hash,
                        "roles": statement.excluded.roles,
                    },
                )
            )


def main() -> None:
    """Seed using MIGRATIONS_DATABASE_URL and SEED_DEMO_PASSWORD from the environment."""
    url = os.environ.get("MIGRATIONS_DATABASE_URL", "")
    password = os.environ.get("SEED_DEMO_PASSWORD", "")
    if not url:
        raise SystemExit("Set MIGRATIONS_DATABASE_URL to the owner role's database URL.")
    if len(password) < MIN_DEMO_PASSWORD_LENGTH:
        raise SystemExit(f"Set SEED_DEMO_PASSWORD (at least {MIN_DEMO_PASSWORD_LENGTH} chars).")
    engine = create_engine(url)
    try:
        seed_demo_users(engine, password)
    finally:
        engine.dispose()
    print(f"Seeded {len(DEMO_USERS)} demo users.")


if __name__ == "__main__":
    main()
