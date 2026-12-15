# Progress

One line per day: date, Day N, what was done, what is left.

- 2026-11-25, Day 1: repository skeleton, docs headings, .env.example. Next: Day 2 backend tooling.
- 2026-11-25, Day 2: backend pyproject with FastAPI and quality tooling (ruff, mypy, vulture, pytest-cov, bandit, pip-audit), minimal app/main.py, one smoke test; all checks green on Python 3.12. Next: Day 3 frontend tooling.
- 2026-11-25, Day 3: Next.js 16 App Router (TS strict, Tailwind v4, ESLint) in frontend/, Prettier, Vitest + React Testing Library, one component test; all four checks green. Next: Day 4 pre-commit, CI and Claude Code hook.
- 2026-11-26, Day 4: pre-commit hooks (linters on commit, tests on push), GitHub Actions CI with backend and frontend jobs, Claude Code edit hook running fast checks; all hooks green locally. Next: green CI run on GitHub, then Day 5 running stack.
- 2026-11-27, Day 5: docker compose stack (Postgres 16 + pgvector, API, web), FastAPI /health, home page streams API status; unit, integration and component tests green. Next: Day 6 models and first migration.
- 2026-12-04, Day 6: SQLAlchemy models and first Alembic migration for users, documents, chunks (pgvector, 768 dims), pii_vault, audit_log; one-shot migrate service in compose; CI backend job gets a Postgres service for migration tests; also pinned opentelemetry-api for FastAPI. Next: Day 7 database roles and RLS.
- 2026-12-06, Day 7: one-time superuser bootstrap creates safedocs_owner and safedocs_app (neither superuser nor BYPASSRLS) and enables pgvector; migration 0002 adds least-privilege grants and RLS + FORCE RLS on documents and chunks (approved-only, role overlap); tests prove role attributes, forced RLS and the app's view. Next: Day 8 RLS proof tests.
- 2026-12-07, Day 8: RLS proof tests as safedocs_app with raw SQL: hr cannot read finance documents or chunks (by ID, role, union, count), unapproved documents and their chunks are invisible, missing/empty/unknown roles see nothing, roles do not carry into the next transaction; every test also runs with RLS disabled as a strict xfail. Next: Day 9 login.
- 2026-12-09, Day 9: Argon2id password hashing, POST /auth/login issuing an HS256 JWT with roles (same 401 and timing for unknown email and wrong password), env-based settings with a 32-char JWT secret minimum, seed script for one demo user per role; tests cover valid login, wrong password, unknown email, expired/tampered/unsigned tokens. Next: Day 10 per-request role context.
