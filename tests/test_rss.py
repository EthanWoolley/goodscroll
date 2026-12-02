import httpx2 as httpx
import pytest
from conftest import rss_feed, signup

from backend.services import rss


async def add(client, headers, url):
    return await client.post("/rss/feeds", json={"url": url}, headers=headers)


async def test_add_list_delete(client, user, web):
    web.add("https://blog.example/feed", httpx.Response(200, content=rss_feed("My Blog")))
    r = await add(client, user, "blog.example/feed")  # scheme added for you
    assert r.status_code == 201, r.text
    assert r.json()["url"] == "https://blog.example/feed"
    assert r.json()["title"] == "My Blog"

    dup = await add(client, user, "https://blog.example/feed")
    assert dup.status_code == 409
    assert dup.json()["code"] == "duplicate"

    feeds = (await client.get("/rss/feeds", headers=user)).json()
    assert [f["title"] for f in feeds] == ["My Blog"]

    # Another user can neither see nor delete it.
    bob = await signup(client, "bob@example.com")
    assert (await client.get("/rss/feeds", headers=bob)).json() == []
    assert (await client.delete(f"/rss/feeds/{feeds[0]['id']}", headers=bob)).status_code == 404

    assert (await client.delete(f"/rss/feeds/{feeds[0]['id']}", headers=user)).status_code == 200
    assert (await client.get("/rss/feeds", headers=user)).json() == []


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/feed",
        "http://internal.test/feed",
        "http://127.0.0.1/feed",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/feed",
        "file:///etc/passwd",
        "ftp://blog.example/feed",
    ],
)
async def test_private_and_odd_urls_are_refused(client, user, web, monkeypatch, url):
    async def resolve(host, port):
        table = {"localhost": {"127.0.0.1"}, "internal.test": {"10.0.0.5"}}
        return table.get(host, {host.strip("[]")})

    monkeypatch.setattr(rss, "resolve_host", resolve)
    r = await add(client, user, url)
    assert r.status_code == 400, url
    assert r.json()["code"] == "invalid_feed"
    assert web.requests == []  # nothing was fetched


async def test_redirect_to_private_host_is_refused(client, user, web):
    web.add(
        "https://blog.example/feed",
        httpx.Response(302, headers={"Location": "http://internal.test/admin"}),
    )
    r = await add(client, user, "https://blog.example/feed")
    assert r.status_code == 400
    assert "isn't allowed" in r.json()["message"]
    assert [str(req.url) for req in web.requests] == ["https://blog.example/feed"]


async def test_public_redirect_is_followed(client, user, web):
    web.add("https://old.example/rss", httpx.Response(301, headers={"Location": "/new"}))
    web.add("https://old.example/new", httpx.Response(200, content=rss_feed("Moved")))
    r = await add(client, user, "https://old.example/rss")
    assert r.status_code == 201
    assert r.json()["title"] == "Moved"


async def test_redirect_loop_stops(client, user, web):
    web.add("https://loop.example/", httpx.Response(302, headers={"Location": "/again"}))
    r = await add(client, user, "https://loop.example/start")
    assert r.status_code == 400
    assert "too many" in r.json()["message"]


async def test_oversized_feed_is_refused(client, user, web):
    web.add("https://big.example/feed", httpx.Response(200, content=b"x" * (rss.MAX_BYTES + 10)))
    r = await add(client, user, "https://big.example/feed")
    assert r.status_code == 400
    assert "too large" in r.json()["message"]


async def test_web_page_is_not_a_feed(client, user, web):
    web.add("https://site.example/", httpx.Response(200, content=b"<html><body>hi</body></html>"))
    r = await add(client, user, "https://site.example/")
    assert r.status_code == 400
    assert "RSS" in r.json()["message"]


async def test_error_status_is_reported(client, user, web):
    web.add("https://gone.example/", httpx.Response(404))
    r = await add(client, user, "https://gone.example/feed")
    assert r.status_code == 400
    assert "404" in r.json()["message"]


def test_clean_summary():
    raw = "<p>Hello &amp; <b>welcome</b></p>\n\n<img src='x'>to   the blog"
    assert rss.clean_summary(raw) == "Hello & welcome to the blog"
    long = "word " * 100
    out = rss.clean_summary(long, max_len=30)
    assert len(out) <= 31 and out.endswith("…")


def test_parse_skips_entries_without_http_links():
    body = rss_feed(count=1).replace(b"https://blog.example", b"javascript:alert(1)//")
    assert rss._parse(body)["entries"] == []


def test_ipv4_mapped_ipv6_is_private():
    assert not rss._is_public("::ffff:127.0.0.1")
    assert not rss._is_public("10.1.2.3")
    assert rss._is_public("93.184.216.34")
