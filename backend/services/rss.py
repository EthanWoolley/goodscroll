"""Fetch and parse RSS and Atom feeds that users add.

Users paste any URL, so every fetch is checked first: only http(s), only public
addresses (no localhost, private ranges or cloud metadata endpoints), at most a
few redirects (each checked again), a size cap and a short timeout. Parsed feeds
are cached for a while so the feed endpoint doesn't refetch on every scroll.
"""

import asyncio
import calendar
import html
import ipaddress
import logging
import re
import socket
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import feedparser

from backend.config import get_settings
from backend.services.cache import TTLCache
from backend.services.http import get_client

log = logging.getLogger(__name__)

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
CACHE_SECONDS = 15 * 60

_feeds = TTLCache(ttl_seconds=CACHE_SECONDS, max_items=2000)


class FeedError(Exception):
    """A feed URL can't be used. The message is shown to the user."""


def clear_cache() -> None:
    _feeds.clear()


def _is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def resolve_host(host: str, port: int) -> set[str]:
    """IP addresses for a host name. Tests replace this to avoid real DNS."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return {info[4][0] for info in infos}


async def check_url_is_public(url: str) -> None:
    """Raise FeedError unless `url` is http(s) and resolves only to public addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise FeedError("Feed URLs must start with http:// or https://")
    if get_settings().allow_private_feed_hosts:
        return
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        addresses = await resolve_host(parts.hostname, port)
    except socket.gaierror as exc:
        raise FeedError("Couldn't find that website. Check the URL.") from exc
    if not addresses or not all(_is_public(a) for a in addresses):
        raise FeedError("That address isn't allowed.")


async def _download(url: str) -> bytes:
    client = get_client()
    for _ in range(MAX_REDIRECTS + 1):
        await check_url_is_public(url)
        try:
            async with client.stream(
                "GET",
                url,
                headers={"Accept": "application/rss+xml, application/atom+xml, */*"},
            ) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location")
                    if not location:
                        raise FeedError("The feed redirected nowhere.")
                    url = urljoin(url, location)
                    continue
                if resp.status_code != 200:
                    raise FeedError(f"The feed returned an error ({resp.status_code}).")
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise FeedError("That feed is too large.")
                return bytes(body)
        except FeedError:
            raise
        except Exception as exc:
            raise FeedError("Couldn't load that feed. Check the URL and try again.") from exc
    raise FeedError("That feed redirects too many times.")


_TAG = re.compile(r"<[^>]+>")


def clean_summary(raw: str, max_len: int = 220) -> str:
    text = html.unescape(_TAG.sub(" ", raw or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    cut = text[: max_len + 1]
    space = cut.rfind(" ")
    return (cut[:space] if space > 0 else text[:max_len]).rstrip(" ,;:") + "…"


def _http_url(value) -> str | None:
    if isinstance(value, str) and value.startswith(("http://", "https://")):
        return value
    return None


def _image_url(entry) -> str | None:
    for attr in ("media_content", "media_thumbnail"):
        items = entry.get(attr) or []
        if items and _http_url(items[0].get("url")):
            return items[0]["url"]
    for enc in entry.get("enclosures") or []:
        if "image" in (enc.get("type") or "").lower() and _http_url(enc.get("href")):
            return enc["href"]
    raw = entry.get("summary") or ""
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw, re.I)
    return _http_url(match.group(1).strip()) if match else None


def _published(entry) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        try:
            return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc).isoformat()
        except (ValueError, OverflowError, TypeError):
            pass
    return ""


def _parse(body: bytes) -> dict:
    parsed = feedparser.parse(body)
    # `version` is empty when feedparser didn't recognise RSS or Atom (a web page).
    if not parsed.get("version") or (not parsed.entries and parsed.bozo):
        raise FeedError("That URL doesn't look like an RSS or Atom feed.")
    title = (parsed.feed.get("title") or "").strip()
    entries = []
    for entry in parsed.entries[:50]:
        link = _http_url(entry.get("link"))
        if not link:
            continue
        entries.append(
            {
                "id": entry.get("id") or link,
                "title": clean_summary(entry.get("title") or "", 200),
                "summary": clean_summary(entry.get("summary") or entry.get("description") or ""),
                "url": link,
                "published_at": _published(entry),
                "image_url": _image_url(entry),
            }
        )
    return {"title": title, "entries": entries}


async def fetch_feed(url: str, *, use_cache: bool = True) -> dict:
    """Return {"title", "entries"} for a feed, raising FeedError if unusable."""
    if use_cache:
        cached = _feeds.get(url)
        if cached is not None:
            return cached
    body = await _download(url)
    result = await asyncio.to_thread(_parse, body)
    _feeds.set(url, result)
    return result


async def fetch_many(feeds: list[tuple[str, str | None]], limit: int = 20) -> list[dict]:
    """Newest entries across several feeds. Broken feeds are skipped, not raised.

    `feeds` is a list of (url, stored title).
    """

    async def one(url: str, stored_title: str | None) -> list[dict]:
        try:
            data = await asyncio.wait_for(fetch_feed(url), timeout=8)
        except Exception as exc:
            log.info("Skipping feed %s: %s", url, exc)
            return []
        source = data["title"] or stored_title or urlsplit(url).hostname or "Feed"
        return [{**e, "source": source} for e in data["entries"]]

    batches = await asyncio.gather(*(one(u, t) for u, t in feeds))
    entries = [e for batch in batches for e in batch]
    entries.sort(key=lambda e: e["published_at"], reverse=True)
    return entries[:limit]
