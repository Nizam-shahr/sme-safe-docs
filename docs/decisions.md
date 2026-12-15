# Decisions

Record each design decision: date, decision, why, alternatives considered.

## 2026-11-25: Initial stack
- **Decision:** FastAPI + PostgreSQL 16/pgvector with row-level security; Next.js App Router + Tailwind + shadcn/ui; Presidio for PII; providers behind one interface (Foundry, Ollama, Fake).
- **Why:** access control enforced in the database; one database for data and vectors; local-first development; UI kit that uses our own Tailwind tokens.
- **Alternatives:** separate vector database (rejected: second store to secure); Ant Design (rejected: second styling system, admin-dashboard look).

## 2026-11-25: Backend packaging and test client
- **Decision:** `backend/pyproject.toml` built with hatchling, installed into a plain `venv` with `pip install -e ".[dev]"`; tool settings (ruff, mypy strict, pytest, coverage, vulture, bandit) live in the same file. Dev extras use `httpx2` rather than `httpx`.
- **Why:** one config file, no extra installer to learn. Starlette 1.x (via FastAPI 0.165) prefers `httpx2` for `TestClient`, type-checks against it, and warns when only `httpx` is installed. `httpx2` is the maintained successor by the same author.
- **Alternatives:** uv or Poetry (rejected for now: extra tool, not installed); keeping `httpx` (rejected: deprecated path for the test client).

## 2026-11-26: Local hooks, CI and line endings
- **Decision:** `pre-commit` with local hooks that call the tools already installed in `backend/.venv` and `frontend/node_modules`; linters run on commit, test suites on push, and CI runs everything. A Claude Code `PostToolUse` hook (`.claude/hooks/fast-checks.mjs`) runs ruff + backend unit tests or eslint + vitest after each edit Claude makes. Line endings: `core.autocrlf=false` in the local repo instead of a `.gitattributes` file.
- **Why:** local hooks use the same tool versions as the project, so there is no second set of versions to keep in sync. Commits stay fast while tests still run before code leaves the machine. Git's CRLF conversion on Windows made Prettier reject every frontend file locally while CI on Linux passed.
- **Known limits:** backend hook entries use the Windows venv path (`backend\.venv\Scripts\*.exe`); macOS/Linux would need `.venv/bin`. CI does not use pre-commit, so it is unaffected.
- **Alternatives:** pre-commit's own tool repos (rejected: duplicate pinned versions, and mypy would need the app's dependencies); `.gitattributes` with `eol=lf` or Prettier `endOfLine: auto` (not chosen).

## 2026-11-27: Running stack
- **Decision:** `uvicorn` serves the FastAPI app. `docker-compose.yml` runs `db` (`pgvector/pgvector:pg16`), `api` and `web`; each waits for the previous one's health check. For now the Postgres superuser is the `POSTGRES_OWNER_USER` from `.env`. The web app reads the API URL from `API_BASE_URL` on the server only, and the home page streams the API status inside `<Suspense>` because Next.js 16 Cache Components requires request-time data to be inside a Suspense boundary.
- **Why:** uvicorn is the standard ASGI server for FastAPI and the smallest addition (`fastapi[standard]` pulls in much more). Health-gated startup keeps the web app from showing "unavailable" while the API is still booting.
- **Open for Day 7:** whether `safedocs_owner` should stay the cluster superuser or become a non-superuser owner created by a separate admin role.
- **Alternatives:** `fastapi run` via `fastapi[standard]` (rejected: extra dependencies); exposing Postgres on a host port (not needed yet).

## 2026-12-04: Pin opentelemetry-api below 1.46
- **Decision:** `opentelemetry-api<1.46` in the backend's runtime dependencies.
- **Why:** opentelemetry-api 1.46.0 (released 2026-12-04) made `get_logger`'s `version` argument keyword-only. FastAPI 0.165.1 still passes it positionally, so every request fails with a `TypeError` and CI went red with no change on our side.
- **Remove when:** a FastAPI release calls `get_logger` with keyword arguments; then drop the pin and re-run CI.

## 2026-12-04: Models and first migration
- **Decision:** SQLAlchemy 2 typed models in `app/db/models.py`; one hand-reviewed Alembic migration (`0001`) that enables pgvector and creates the five Day 6 tables. Alembic reads the owner connection from `MIGRATIONS_DATABASE_URL`, never from `alembic.ini`. Compose runs migrations in a one-shot `migrate` service, and `api` waits for it to finish successfully.
- **Embedding size:** `vector(768)`, the native size of `nomic-embed-text` (Ollama) and a size Foundry's `text-embedding-3-*` models return when asked for 768 dimensions. Changing it later needs a migration and re-embedding.
- **Safe defaults:** `label_status` defaults to `suggested` and a CHECK constraint allows only `suggested | approved | rejected`; `allowed_roles` defaults to an empty array, so a row nobody has labelled is visible to no role once RLS arrives (Day 7). `audit_log.task_type` is limited to the six task types. `audit_log.template_id` has no foreign key yet because the `templates` table arrives with the workspace tasks.
- **Why a migrate service:** only that container gets the owner credentials; the running API does not.
- **Local access:** Postgres is published on `127.0.0.1:5432` only, for host migrations and tests. Connection URLs use `127.0.0.1`, not `localhost`: on this Windows setup psycopg tries IPv6 first and each connection stalls for about two minutes.
- **Tests:** unit tests on the model metadata; integration tests run `alembic upgrade head`, `alembic check`, the label rules and `downgrade base` against `TEST_DATABASE_URL`, skipped when it is unset. `alembic check` does not compare CHECK constraints or server defaults, so those are tested directly.
- **Alternatives:** running migrations in the API container at startup (rejected: the API would hold owner credentials); `vector(1536)` for OpenAI-size embeddings (rejected: the local model is 768).

## 2026-12-06: Database roles and row-level security
- **Decision:** the Postgres superuser is used only for a one-time bootstrap (`db/init/10-bootstrap.sh`, run from `docker-entrypoint-initdb.d` locally and as a step in CI). It creates two fixed roles, both `NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE`: `safedocs_owner` owns the database and runs migrations; `safedocs_app` is the only role the API uses. It also enables pgvector, which is not a trusted extension and needs a superuser. Migration `0002` (run as the owner) grants the app least privilege (`SELECT` on users, documents, chunks, pii_vault; `INSERT` on audit_log) and enables **and forces** RLS on `documents` and `chunks`.
- **Policies:** `safedocs_app` may read a document only when `label_status = 'approved'` and its `allowed_roles` overlap `app.user_roles` (set per transaction with `set_config(..., true)`); a chunk needs overlapping roles **and** an approved parent document. An unset or empty `app.user_roles` matches nothing. Because FORCE applies RLS to the table owner too, `safedocs_owner` has an explicit `FOR ALL USING (true)` policy for migrations and seeding; the API never connects as the owner, and tests check both roles' attributes.
- **Why:** superusers and `BYPASSRLS` roles ignore RLS entirely, even with FORCE. Keeping the owner a normal role means the only identity that can bypass RLS is the bootstrap superuser, which no application component holds. It also matches production: **Azure Database for PostgreSQL Flexible Server has no true superuser**; the admin login is a member of `azure_pg_admin`, and extensions such as `vector` must be allow-listed (`azure.extensions`) and created by that admin. The same two-role design works there unchanged, with the bootstrap run once by the Azure admin.
- **Consequences:** role names are fixed (`safedocs_owner`, `safedocs_app`), so `.env` no longer has `*_USER` variables; the superuser is `POSTGRES_ADMIN_USER`. The bootstrap runs only on an empty volume, so changing database passwords later needs `ALTER ROLE` or `docker compose down -v`. Migration `0001` no longer drops the `vector` extension on downgrade, since the owner may not. The db health check uses TCP so `migrate` cannot start while the bootstrap is still running. Write access for the app (ingestion, label review) will come with its own policies in later days.
- **Alternatives:** keeping the owner as the Docker superuser (rejected by the author: anyone with the owner password would bypass RLS); creating the roles in an Alembic migration (not possible without a superuser connection, and it would put role passwords in migrations).

## 2026-12-07: How the RLS proof tests prove RLS
- **Decision:** `backend/tests/integration/test_rls.py` runs every test twice: once as migrated, once with RLS disabled on `documents` and `chunks`. The second run is marked `xfail(strict=True)`, so CI fails if any test still passes without RLS. All queries run as `safedocs_app` with raw SQL (by ID, by role, `UNION`, `count(*)`), not through application code.
- **Why:** the roadmap's "done when the tests fail with RLS disabled" becomes a check that runs on every CI build, not a one-off manual step. A test that cannot fail without RLS would give false confidence.
- **Known limit:** RLS trusts `app.user_roles`, and `safedocs_app` can set it, so code that can run arbitrary SQL in the API's connection could claim other roles. The defence is that no user or model input ever becomes SQL: the API sets the roles from the verified JWT, queries are parameterised, and the LLM never gets database access. Recorded for the threat model.

## 2026-12-09: Login, password hashing and tokens
- **Decision:** passwords are hashed with Argon2id via `argon2-cffi` (library defaults). `POST /auth/login` returns an HS256 JWT from `PyJWT` with `sub` (user ID), `roles`, `iat` and `exp` (default 60 minutes). Verification pins the algorithm to HS256 and requires all four claims, so unsigned (`alg=none`), tampered, expired or claim-less tokens are rejected. Settings come from environment variables with plain Python (`app/config.py`); the API refuses to start without `DATABASE_URL` or with a `JWT_SECRET` shorter than 32 characters.
- **Login behaviour:** emails are trimmed and lower-cased. Unknown email and wrong password return the same 401 body, and an unknown email still runs a full Argon2 check against a placeholder hash, so neither the answer nor the timing reveals which emails exist. Login reads `users` as `safedocs_app` (it has `SELECT` on `users`; there is no RLS on that table).
- **Demo users:** `python -m app.db.seed` (run as `safedocs_owner`, since the app role cannot write users) creates or resets one user per role at `@brindley.example`, a reserved example domain, all with `SEED_DEMO_PASSWORD` from the environment; no password is stored in the repository.
- **Why:** Argon2id is OWASP's first recommendation for password storage; PyJWT is small, typed and what FastAPI's docs use. A plain settings module avoids another dependency for three values.
- **Not yet:** login rate limiting and account lockout; token revocation (tokens stay valid until they expire, so the expiry is kept short). The token is validated per request and turned into the database role context on Day 10, and the web app stores it in an httpOnly cookie when the login page is built.
- **Alternatives:** `pwdlib` (thin wrapper over the same library) and `bcrypt` (72-byte password limit, no longer the first recommendation); `pydantic-settings` (extra dependency).

## 2026-12-15: Per-request role context
- **Decision:** `app/auth/dependencies.py` has two FastAPI dependencies. `get_current_user` reads `Authorization: Bearer <JWT>` and verifies it; a missing, malformed, expired or wrongly signed token, or a role that is empty or contains a comma, gets the same 401. `get_role_session` then runs `SELECT set_config('app.user_roles', '<roles joined by commas>', true)` as the first statement of the request's transaction, so the RLS policies filter every query in that request. Every data endpoint must use `get_role_session`; `GET /me` is the first.
- **Why transaction-local (`true`):** the setting ends with the transaction, so a pooled connection never carries one user's roles into the next request. A test with a committing route proves it; with a session-wide setting (`false`) that test fails.
- **Why reject commas:** the policies split `app.user_roles` on commas, so a role such as `hr,finance` would grant two roles. Tokens are signed by us, so this is defence in depth.
- **Consequences:** roles come from the token, not the database, so a role change takes effect when the user's token expires (60 minutes by default). A handler that commits and then queries again in the same request runs without roles and sees nothing; that fails safe. `/me` returns 401 if the token's user no longer exists.
- **Testing without a documents endpoint:** the roadmap's "hr and finance see different rows" is tested on a small test-only app that uses the real dependencies; the production app gains no endpoint before the documents work needs one.
