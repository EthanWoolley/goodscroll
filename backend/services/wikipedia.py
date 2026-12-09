"""Wikipedia: article summaries, category browsing and random articles.

All calls are async, time out quickly and return empty results on failure, so
a slow or unreachable Wikipedia never breaks the feed. Responses are cached in
memory because the same categories and articles come up for many users.
"""

import asyncio
import logging
import random
import re
from urllib.parse import quote

from backend.services.cache import TTLCache
from backend.services.http import get_client

log = logging.getLogger(__name__)

API_URL = "https://en.wikipedia.org/w/api.php"
SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/{}"

INTEREST_TO_CATEGORY = {
    "Technology": "Category:Technology",
    "Science": "Category:Science",
    "History": "Category:History",
    "Design": "Category:Design",
    "Business": "Category:Business",
    "Psychology": "Category:Psychology",
    "Philosophy": "Category:Philosophy",
    "Health": "Category:Health",
    "Economics": "Category:Economics",
    "Space": "Category:Outer_space",
    "Politics": "Category:Politics",
    "Mathematics": "Category:Mathematics",
    "Art": "Category:Arts",
    "Music": "Category:Music",
    "Cars": "Category:Automobiles",
    "Sport": "Category:Sports",
    "Food": "Category:Food_and_drink",
    "Nature": "Category:Nature",
}
CATEGORY_TO_INTEREST = {v: k for k, v in INTEREST_TO_CATEGORY.items()}

DRILLDOWN_READ_THRESHOLD = 3
SUBCATEGORY_OPTIONS_COUNT = 8

_summaries = TTLCache(ttl_seconds=24 * 3600, max_items=5000)
_category_pages = TTLCache(ttl_seconds=6 * 3600, max_items=500)
_subcategories = TTLCache(ttl_seconds=24 * 3600, max_items=500)


def clear_caches() -> None:
    _summaries.clear()
    _category_pages.clear()
    _subcategories.clear()


def truncate_text(text: str, max_len: int = 300) -> str:
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    truncated = text[: max_len + 1]
    last_space = truncated.rfind(" ")
    cut = truncated[:last_space] if last_space > 0 else text[:max_len]
    return cut.rstrip(" ,;:") + "…"


def strip_category_prefix(title: str) -> str:
    title = title[len("Category:"):] if title.startswith("Category:") else title
    return title.replace("_", " ")


def ensure_category_prefix(cat: str) -> str:
    s = (cat or "").strip()
    if not s or s.startswith("Category:"):
        return s
    return f"Category:{s.replace(' ', '_')}"


async def _api_get(params: dict) -> dict | None:
    params = {**params, "format": "json", "formatversion": "2"}
    try:
        resp = await get_client().get(API_URL, params=params)
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception as exc:  # network errors, timeouts, bad JSON
        log.info("Wikipedia API request failed: %s", exc)
        return None


async def fetch_summary(term: str) -> dict | None:
    """Summary for an article title or search term, or None."""
    slug = (term or "").strip().replace(" ", "_")
    if not slug:
        return None
    cached = _summaries.get(slug)
    if cached is not None:
        return cached or None
    try:
        resp = await get_client().get(
            SUMMARY_URL.format(quote(slug, safe="")), follow_redirects=True
        )
        data = resp.json() if resp.status_code == 200 else None
    except Exception as exc:
        log.info("Wikipedia summary for %r failed: %s", term, exc)
        return None
    result = None
    if data and data.get("type") != "disambiguation":
        extract = data.get("extract") or data.get("description")
        urls = data.get("content_urls") or {}
        page_url = (urls.get("mobile") or {}).get("page") or (urls.get("desktop") or {}).get(
            "page"
        )
        if extract and page_url:
            thumb = data.get("thumbnail") or {}
            result = {
                "title": data.get("title") or term,
                "extract": truncate_text(extract, 300),
                "url": page_url,
                "thumbnail_url": thumb.get("source") if isinstance(thumb, dict) else None,
            }
    _summaries.set(slug, result or {})
    return result


async def _category_members(category: str, member_type: str, limit: int) -> list[str]:
    data = await _api_get(
        {
            "action": "query",
            "list": "categorymembers",
            "cmtitle": category,
            "cmtype": member_type,
            "cmlimit": str(limit),
        }
    )
    if not data:
        return []
    return [m["title"] for m in data.get("query", {}).get("categorymembers", []) if "title" in m]


async def top_subcategories(category: str, count: int = SUBCATEGORY_OPTIONS_COUNT) -> list[str]:
    """The `count` biggest subcategories of a category, by article count."""
    cached = _subcategories.get(category)
    if cached is not None:
        return cached[:count]
    subcats = await _category_members(category, "subcat", 50)
    sizes: dict[str, int] = {}
    if subcats:
        data = await _api_get(
            {"action": "query", "titles": "|".join(subcats), "prop": "categoryinfo"}
        )
        for page in (data or {}).get("query", {}).get("pages", []):
            sizes[page.get("title", "")] = (page.get("categoryinfo") or {}).get("pages", 0)
    subcats.sort(key=lambda s: sizes.get(s, 0), reverse=True)
    _subcategories.set(category, subcats, ttl=None if subcats else 600)
    return subcats[:count]


async def random_articles(
    category: str, count: int = 1, exclude_titles: set[str] | None = None
) -> list[dict]:
    """Summaries of up to `count` random articles in a category."""
    exclude_titles = exclude_titles or set()
    pages = _category_pages.get(category)
    if pages is None:
        pages = await _category_members(category, "page", 500)
        _category_pages.set(category, pages, ttl=None if pages else 600)
    candidates = [p for p in pages if p not in exclude_titles]
    if not candidates:
        return []
    chosen = random.sample(candidates, min(count * 2, len(candidates)))
    summaries = await asyncio.gather(*(fetch_summary(t) for t in chosen))
    articles = []
    for s in summaries:
        if s and s["title"] not in exclude_titles:
            articles.append({**s, "source_category": category})
        if len(articles) >= count:
            break
    return articles
