# Agent instructions

## Overview

GoodScroll is a two-service app: a Python FastAPI backend and a React Native
Expo frontend. `README.md` has the setup and run commands; this file covers what
is specific to working in the repo rather than using it.

## Layout

| Path | What lives there |
|------|------------------|
| `backend/routes/` | FastAPI endpoints. `feed.py` builds the interleaved feed; `auth.py` accounts. |
| `backend/services/` | `llm.py` is the only code that calls Anthropic; `agent.py` holds the prompts and schemas; `pipeline.py` the background jobs; `fake_llm.py` canned answers. Also the Wikipedia and RSS clients. |
| `backend/db/` | SQLAlchemy models and the async session/engine. |
| `backend/legal/` | Privacy policy and terms, served at `/privacy` and `/terms`. |
| `alembic/versions/` | Migrations. |
| `tests/` | pytest against a real PostgreSQL. `conftest.py` mocks the web and the AI. |
| `app/` | The Expo app. `api/client.ts` is the single place the backend is called from; `navigation.tsx` the screen map; `lib/deck.ts` card actions. |
| `e2e/` | Playwright walk through the web build (`run.mjs`) and a static server for it. |
| `scripts/` | `launch_backend.sh`, `docker-entrypoint.sh`, `seed_from_sqlite.py`, `claim_legacy_data.py`. |

## Services

| Service | Command | Port |
|---------|---------|------|
| Backend (FastAPI) | `make api`, or `.venv/bin/uvicorn backend.main:app --reload` | 8000 |
| Backend, canned AI | `make api-demo` (`GOODSCROLL_FAKE_LLM=1`) | 8000 |
| Frontend (Expo web) | `make web`, or `cd app && npx expo start --web` | 8081 by default |

Run both from the repo root. The backend needs PostgreSQL running and
`alembic upgrade head` applied; it does not create tables itself.

Every route except `/health`, `/privacy`, `/terms`, the interest options and
the auth entry points needs `Authorization: Bearer <token>` from
`/auth/signup` or `/auth/login`.

In a non-interactive environment, set `CI=1` before `expo start` to skip the
interactive prompts.

## Environment

Two `.env` files, both gitignored, both with a checked-in `.env.example`:

- `.env` at the repo root — `DATABASE_URL` and the rest of `backend/config.py`.
  Loaded by `python-dotenv` in `backend/main.py`, `alembic/env.py` and the
  scripts. Read settings through `get_settings()`, not `os.getenv`.
- `app/.env` — `EXPO_PUBLIC_API_URL`, the backend base URL. Optional; the app
  falls back to `http://127.0.0.1:8000`.

`.env.example` is the source of truth for what the code reads. If you add a new
variable, add it there in the same commit.

Users bring their own Anthropic key: the app sends it in the `X-Anthropic-Key`
header. The server's `ANTHROPIC_API_KEY` is only used when
`ALLOW_SERVER_KEY=true`. AI routes also need the user's `ai_consent` flag.

## Checks

`make check` runs lint and types:

- `ruff check .` — configured in `pyproject.toml`, line length 100.
- `cd app && npm run typecheck` — `tsc --noEmit`.

`make test` runs the backend tests. They need PostgreSQL and a database they
may wipe: `TEST_DATABASE_URL`, default `scrollapp_test`. No test reaches the
network or Anthropic: use the `web` fixture (`web.add(prefix, response)`) and
the `ai` fixture (`FakeBackend`).

`make e2e` walks the web build with Playwright against `make api-demo`; see
`e2e/README.md`. Run it after changing screens or navigation.

All four run in CI on push and pull request (`.github/workflows/ci.yml`).

Two ruff exemptions are deliberate and should not be "cleaned up":

- `E402` is ignored in `backend/main.py`, `alembic/env.py` and the scripts.
  Import order there is load-bearing — `load_dotenv()` has to run before
  `backend.db.session` is imported, because that module reads `DATABASE_URL` at
  import time.
- `fastapi.Depends` is registered as an immutable call, so `db: AsyncSession =
  Depends(get_db)` does not trip `B008`.

## Gotchas

- Prompt text in `backend/services/` is wrapped with backslash line
  continuations to stay under the line limit. The backslashes are what keep the
  strings byte-identical to how they read; if you reflow a prompt, keep them, or
  you will silently change what is sent to the model.
- `EXPO_PUBLIC_API_URL` is compiled into the bundle at build time. After
  changing `app/.env`, restart the Expo dev server — hot reload will not pick it
  up. `npx expo start --clear` if a stale value persists.
- `uvicorn` binds `127.0.0.1` by default and IPv4 only. A browser that resolves
  `localhost` to IPv6 `::1` will fail to connect; this is why `api/client.ts`
  defaults to `127.0.0.1` rather than `localhost`. `launch_backend.sh` passes
  `--host 0.0.0.0` for access from other devices.
- Schema changes need an Alembic migration. `tests/test_migrations.py` fails if
  the models and migrations drift apart.
- Live updates (`/events`) and rate limits live in process memory. Run one API
  process; `--workers` above 1 breaks them silently.
- AI work runs as FastAPI background tasks. A project's `status` is the lock:
  routes move it to `generating` with `pipeline.claim()` before scheduling a
  job. On startup, `recover_interrupted()` fails anything left `generating`.
- Models are named in one place: `ANTHROPIC_MODEL` (default `claude-opus-5-5`).
  `llm.py` adds server-side refusal fallbacks for Claude 5-family models.
- On the web, stack navigation keeps earlier screens in the page, hidden. In
  Playwright, filter locators with `{ visible: true }`. Only the current card in
  a deck is exposed to assistive tech.
- `scripts/seed_from_sqlite.py --email <owner>` is a no-op, exiting 0, if no
  SQLite file is present. It is optional; skip it on a fresh install. The owner
  account must exist first.
- Data from before accounts existed belongs to `legacy@goodscroll.invalid`
  after migrating; `scripts/claim_legacy_data.py` moves it to a real account.
