"""Test setup: a real PostgreSQL database, the fake AI and no outbound network.

Point TEST_DATABASE_URL at an empty database you don't mind wiping. It defaults
to `scrollapp_test` on the local Docker Postgres from the README.
"""

import os

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:password@localhost:5432/scrollapp_test",
)
# Must be set before anything imports backend.db.session.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["GOODSCROLL_FAKE_LLM"] = "0"
os.environ["ALLOW_SERVER_KEY"] = "0"
os.environ.pop("ANTHROPIC_API_KEY", None)

import httpx2 as httpx  # noqa: E402
import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from alembic import command  # noqa: E402
from backend import mailer, ratelimit  # noqa: E402
from backend.config import normalise_database_url  # noqa: E402
from backend.db.models import Base  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services import http as http_service  # noqa: E402
from backend.services import llm, rss, wikipedia  # noqa: E402
from backend.services.fake_llm import FakeBackend  # noqa: E402

SYNC_URL = normalise_database_url(TEST_DATABASE_URL, driver="psycopg2")
API_KEY = "sk-ant-test-key"


def reset_schema() -> None:
    engine = create_engine(SYNC_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()


def run_migrations(revision: str = "head") -> None:
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(cfg, revision)


@pytest.fixture(scope="session", autouse=True)
def database():
    reset_schema()
    run_migrations()
    yield


class Web:
    """Stand-in for the internet. Register responses by URL prefix."""

    def __init__(self) -> None:
        self.routes: list[tuple[str, object]] = []
        self.requests: list[httpx.Request] = []

    def add(self, prefix: str, handler) -> None:
        """handler: a callable(request) -> httpx.Response, or a ready Response."""
        self.routes.insert(0, (prefix, handler))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        for prefix, handler in self.routes:
            if url.startswith(prefix):
                return handler(request) if callable(handler) else handler
        return httpx.Response(404, text="not mocked")


@pytest.fixture(autouse=True)
def clean_state():
    engine = create_engine(SYNC_URL)
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    engine.dispose()
    ratelimit.reset_all()
    wikipedia.clear_caches()
    rss.clear_cache()
    yield


@pytest.fixture
def web(monkeypatch):
    mock = Web()
    http_service.set_transport(httpx.MockTransport(mock))

    async def fake_resolve(host: str, port: int) -> set[str]:
        table = {"localhost": {"127.0.0.1"}, "internal.test": {"10.0.0.5"}}
        return table.get(host, {"93.184.216.34"})

    monkeypatch.setattr(rss, "resolve_host", fake_resolve)
    yield mock
    http_service.set_transport(None)


@pytest.fixture
def ai():
    backend = FakeBackend()
    llm.set_backend(backend)
    yield backend
    llm.set_backend(None)


@pytest.fixture
def outbox():
    mailer.outbox = []
    yield mailer.outbox
    mailer.outbox = None


@pytest.fixture
async def client(web, ai):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def signup(
    client, email: str = "ada@example.com", password: str = "correct horse", consent: bool = True
) -> dict:
    """Create an account and return headers that act as that user."""
    resp = await client.post("/auth/signup", json={"email": email, "password": password})
    assert resp.status_code == 201, resp.text
    headers = {"Authorization": f"Bearer {resp.json()['token']}", "X-Anthropic-Key": API_KEY}
    if consent:
        r = await client.patch("/auth/me", json={"ai_consent": True}, headers=headers)
        assert r.status_code == 200
    return headers


@pytest.fixture
async def user(client) -> dict:
    return await signup(client)


async def create_project(client, headers, **overrides) -> dict:
    body = {
        "title": "Portfolio site",
        "description": "A personal site to show my design work.",
        "project_type": "creating",
        **overrides,
    }
    resp = await client.post("/projects", json=body, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def answer_all(client, headers, project_id: str) -> dict:
    cards = (await client.get(f"/projects/{project_id}/cards", headers=headers)).json()
    questions = [c for c in cards if c["type"] in ("multiple_choice", "open_ended")]
    answers = [
        {"card_id": c["id"], "answer": (c["options"] or ["My answer"])[0]} for c in questions
    ]
    resp = await client.post(
        f"/projects/{project_id}/answers", json={"answers": answers}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def mock_wikipedia(
    web,
    pages: dict[str, list[str]] | None = None,
    subcats: dict[str, dict[str, int]] | None = None,
    missing: set[str] | None = None,
) -> None:
    """Fake Wikipedia. `pages`: category -> article titles; `subcats`: category ->
    {subcategory: article count}. Every article title has a summary unless listed
    in `missing`."""
    import json
    from urllib.parse import unquote

    pages = pages or {}
    subcats = subcats or {}
    missing = missing or set()

    def api(request: httpx.Request) -> httpx.Response:
        q = dict(request.url.params)
        if q.get("list") == "categorymembers":
            if q["cmtype"] == "page":
                titles = pages.get(q["cmtitle"], [])
            else:
                titles = list(subcats.get(q["cmtitle"], {}))
            members = [{"title": t} for t in titles]
            return httpx.Response(200, json={"query": {"categorymembers": members}})
        if q.get("prop") == "categoryinfo":
            sizes = {k: v for d in subcats.values() for k, v in d.items()}
            result = [
                {"title": t, "categoryinfo": {"pages": sizes.get(t, 0)}}
                for t in q["titles"].split("|")
            ]
            return httpx.Response(200, json={"query": {"pages": result}})
        return httpx.Response(400)

    def summary(request: httpx.Request) -> httpx.Response:
        slug = unquote(request.url.path.rsplit("/", 1)[-1])
        title = slug.replace("_", " ")
        if title in missing:
            return httpx.Response(404)
        body = {
            "type": "standard",
            "title": title,
            "extract": f"{title} is a thing worth reading about.",
            "content_urls": {"mobile": {"page": f"https://en.m.wikipedia.org/wiki/{slug}"}},
        }
        return httpx.Response(200, content=json.dumps(body).encode())

    web.add("https://en.wikipedia.org/w/api.php", api)
    web.add("https://en.wikipedia.org/api/rest_v1/page/summary/", summary)


RSS_BODY = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>{title}</title>
{items}
</channel></rss>"""


def rss_feed(title: str = "Test Feed", count: int = 3, day: int = 1) -> bytes:
    items = "".join(
        f"<item><title>Post {i}</title><link>https://blog.example/{title}/{i}</link>"
        f"<guid>{title}-{i}</guid>"
        f"<description>&lt;p&gt;Body of &lt;b&gt;post {i}&lt;/b&gt;&lt;/p&gt;</description>"
        f"<pubDate>Mon, {day + i:02d} Jun 2026 10:00:00 GMT</pubDate></item>"
        for i in range(1, count + 1)
    )
    return RSS_BODY.format(title=title, items=items).encode()
