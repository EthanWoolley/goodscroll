"""Settings read from the environment.

Every variable here is listed in `.env.example`. Read settings through
`get_settings()` rather than `os.getenv` so tests can override them in one place.
"""

import os
from dataclasses import dataclass, field
from functools import lru_cache

DEFAULT_DATABASE_URL = "postgresql+asyncpg://postgres:password@localhost:5432/scrollapp"


def normalise_database_url(url: str, driver: str = "asyncpg") -> str:
    """Turn a provider URL (postgres://, postgresql://) into one SQLAlchemy accepts.

    Hosts such as Render, Railway and Fly hand out `postgres://user:pass@host/db`,
    sometimes with `?sslmode=require`. asyncpg spells that `ssl=require`, and
    psycopg2 (used by Alembic) spells it `sslmode=require`.
    """
    if not url:
        return url
    for prefix in (
        "postgres://",
        "postgresql://",
        "postgresql+asyncpg://",
        "postgresql+psycopg2://",
    ):
        if url.startswith(prefix):
            url = f"postgresql+{driver}://" + url[len(prefix) :]
            break
    if driver == "asyncpg":
        url = url.replace("sslmode=", "ssl=")
    else:
        url = url.replace("?ssl=", "?sslmode=").replace("&ssl=", "&sslmode=")
    return url


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    # BYOK: by default every AI call must carry the user's own key. Set this to
    # true only if you want the server's ANTHROPIC_API_KEY used as a fallback,
    # which means you pay for every user's calls.
    allow_server_key: bool = False
    anthropic_model: str = "claude-opus-5-5"
    cors_origins: list[str] = field(default_factory=lambda: ["*"])
    session_days: int = 90
    contact_email: str = "hello@example.com"
    sentry_dsn: str = ""
    environment: str = "development"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    web_snippets: bool = True
    fake_llm: bool = False
    wikipedia_user_agent: str = "GoodScroll/1.0 (learning feed app)"
    # Proxies in front of the API that append to X-Forwarded-For (1 on Render,
    # Fly or behind one load balancer; 0 when clients connect directly).
    forwarded_hops: int = 0
    # Lets tests point RSS fetching at local servers. Never enable in production.
    allow_private_feed_hosts: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings(
        database_url=normalise_database_url(os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL),
        allow_server_key=_bool("ALLOW_SERVER_KEY", False),
        anthropic_model=os.getenv("ANTHROPIC_MODEL") or "claude-opus-5-5",
        cors_origins=_list("CORS_ORIGINS", ["*"]),
        session_days=int(os.getenv("SESSION_DAYS") or 90),
        contact_email=os.getenv("CONTACT_EMAIL") or "hello@example.com",
        sentry_dsn=os.getenv("SENTRY_DSN") or "",
        environment=os.getenv("ENVIRONMENT") or "development",
        smtp_host=os.getenv("SMTP_HOST") or "",
        smtp_port=int(os.getenv("SMTP_PORT") or 587),
        smtp_user=os.getenv("SMTP_USER") or "",
        smtp_password=os.getenv("SMTP_PASSWORD") or "",
        smtp_from=os.getenv("SMTP_FROM") or "",
        web_snippets=_bool("WEB_SNIPPETS", True),
        fake_llm=_bool("GOODSCROLL_FAKE_LLM", False),
        wikipedia_user_agent=os.getenv("WIKIPEDIA_USER_AGENT")
        or "GoodScroll/1.0 (learning feed app)",
        forwarded_hops=int(os.getenv("FORWARDED_HOPS") or 0),
        allow_private_feed_hosts=_bool("ALLOW_PRIVATE_FEED_HOSTS", False),
    )
