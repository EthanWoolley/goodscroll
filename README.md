# GoodScroll

A scrolling feed that moves your projects forward. Tell it what you're making
or learning; Claude asks you sharp questions one card at a time, works out when
it understands the project, and writes it up as a brief. Between questions the
feed mixes in flashcards, short explainers, Wikipedia articles and your RSS
feeds.

The product specification lives in [scroll-app-spec.md](scroll-app-spec.md).
[LAUNCH.md](LAUNCH.md) lists what's left to do before real users arrive.

## How it fits together

- **App** (`app/`): React Native and Expo, one codebase for iOS, Android and
  the web. Users sign in with email and password.
- **API** (`backend/`): FastAPI on PostgreSQL. AI work runs in background jobs;
  the app hears about results over server-sent events (`GET /events`).
- **AI**: Claude via the Anthropic API, `claude-opus-5-5` by default
  (`ANTHROPIC_MODEL` changes it). Users bring their own Anthropic key: the app
  keeps it in the device keychain and sends it with each AI request. The server
  never stores it.

## Requirements

- Python 3.12 or newer
- Node.js 20 or newer (CI uses 22)
- Docker, for the local PostgreSQL instance
- An Anthropic API key, to try the real thing (`make api-demo` runs without one)

## Quick start

```bash
make install                 # virtualenv + Python deps + npm install
make db                      # start PostgreSQL 16 in Docker
cp .env.example .env         # the defaults work locally
make migrate                 # apply database migrations
make api                     # serve the API on http://localhost:8000
```

Then, in a second terminal:

```bash
make web                     # start the Expo app in the browser
```

Create an account, paste your Anthropic key when asked, and start a project.

To try everything without an Anthropic key or spending tokens, run
`make api-demo` instead of `make api`. Claude is swapped for canned answers and
any key is accepted (one starting with `bad` is rejected, to show the error).

Password reset emails need SMTP settings in `.env`. Without them the email,
including its code, is written to the API's log.

## Phones

```bash
cd app && npx expo start
```

Scan the QR code with Expo Go. The app talks to `http://127.0.0.1:8000` by
default, which on a phone is the phone itself; copy `app/.env.example` to
`app/.env` and set your computer's LAN address:

```bash
EXPO_PUBLIC_API_URL=http://192.168.1.42:8000
```

Restart the Expo dev server after changing `app/.env`; the value is compiled
into the bundle. The API also needs to listen beyond localhost:
`scripts/launch_backend.sh` does that.

## Tests and checks

```bash
make check                   # ruff + TypeScript
make test                    # backend tests against PostgreSQL
make e2e                     # Playwright walk through the web build
```

`make test` needs a `scrollapp_test` database it can wipe (create it once with
`createdb -h localhost -U postgres scrollapp_test`, or set `TEST_DATABASE_URL`).
`make e2e` needs `make api-demo` running; see [e2e/README.md](e2e/README.md).
CI runs all of them on every push.

## Deploying

- `Dockerfile` builds the API. On start it runs migrations, then serves on
  `$PORT` with one process (live updates and rate limits live in memory).
- `docker-compose.yml` runs PostgreSQL and the API together locally.
- `render.yaml` is a Render Blueprint for the API, its database and the web
  build of the app as a static site.
- `app/eas.json` has Expo build profiles for TestFlight and Play Store builds.

[LAUNCH.md](LAUNCH.md) walks through the order.

## Core loop

1. Create a project with a description.
2. Claude writes four to six question cards.
3. Answer or skip them in the feed.
4. Once a round is answered, Claude reads everything and writes the next
   round, or decides it has enough.
5. A "write it up" card appears; Claude turns the answers into a document
   you can share. Learning projects also get flashcards and explainers.
