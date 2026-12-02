"""RSS and Atom feeds the user has connected."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import RssFeed, User
from backend.db.session import get_db
from backend.schemas import RssFeedAdd, RssFeedOut
from backend.security import current_user
from backend.services import rss
from backend.services.queries import parse_uuid

router = APIRouter(prefix="/rss", tags=["rss"])

MAX_FEEDS = 50


def feed_out(row: RssFeed) -> RssFeedOut:
    return RssFeedOut(
        id=str(row.id), url=row.url, title=row.title, created_at=row.created_at.isoformat()
    )


def _error(code: str, message: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


@router.get("/feeds", response_model=list[RssFeedOut])
async def list_feeds(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(
            select(RssFeed).where(RssFeed.user_id == user.id).order_by(RssFeed.created_at)
        )
    ).all()
    return [feed_out(r) for r in rows]


@router.post("/feeds", response_model=RssFeedOut, status_code=201)
async def add_feed(
    body: RssFeedAdd, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    url = body.url.strip()
    if "://" not in url:
        url = "https://" + url
    existing = await db.scalar(
        select(RssFeed).where(RssFeed.user_id == user.id, RssFeed.url == url)
    )
    if existing:
        raise _error("duplicate", "You've already added that feed.", 409)
    count = len((await db.scalars(select(RssFeed.id).where(RssFeed.user_id == user.id))).all())
    if count >= MAX_FEEDS:
        raise _error("too_many", f"You can connect up to {MAX_FEEDS} feeds.")
    # Fetch it now so a typo or a web page gets caught here, not silently later.
    try:
        parsed = await rss.fetch_feed(url, use_cache=False)
    except rss.FeedError as exc:
        raise _error("invalid_feed", str(exc)) from exc
    feed = RssFeed(
        user_id=user.id,
        url=url,
        title=parsed["title"] or None,
        created_at=datetime.now(timezone.utc),
    )
    db.add(feed)
    await db.commit()
    return feed_out(feed)


@router.delete("/feeds/{feed_id}")
async def delete_feed(
    feed_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        delete(RssFeed).where(RssFeed.id == parse_uuid(feed_id), RssFeed.user_id == user.id)
    )
    await db.commit()
    if result.rowcount == 0:
        raise _error("not_found", "Feed not found.", 404)
    return {"ok": True}
