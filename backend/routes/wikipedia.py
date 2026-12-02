"""Wikipedia cards in the feed.

Three kinds: articles from the user's interest categories, articles matching
their projects' keywords, and "which of these sub-topics interest you?"
questions that narrow an interest down.

`collect()` builds all three for the feed. It reads what it needs from the
database, then does every Wikipedia request in parallel under a time limit,
then writes back what was shown. A slow Wikipedia costs the feed its Wikipedia
cards, never the whole feed.
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import (
    Project,
    ProjectKeyword,
    User,
    UserInterest,
    WikiCategoryRead,
    WikiInterestAnswer,
    WikiInterestCard,
    WikipediaShown,
)
from backend.db.session import get_db
from backend.schemas import WikiInterestAnswerSubmit
from backend.security import current_user
from backend.services import wikipedia
from backend.services.queries import parse_uuid

router = APIRouter(prefix="/wikipedia", tags=["wikipedia"])

NETWORK_BUDGET_SECONDS = 6
PROJECT_MAX_CARDS = 3
INTEREST_CATEGORIES_PER_FEED = 3
EXCLUDE_DAYS = 14
SKIP_COOLDOWN = timedelta(days=7)
MAX_NEW_QUESTIONS = 2


@dataclass
class WikiFeed:
    articles: list[dict] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)


async def _within_budget(coro, default):
    try:
        return await asyncio.wait_for(coro, timeout=NETWORK_BUDGET_SECONDS)
    except Exception:
        return default


async def active_categories(db: AsyncSession, user: User) -> list[str]:
    """The user's interests plus every sub-topic they picked, most specific last."""
    interests = await db.scalar(
        select(UserInterest.interests).where(UserInterest.user_id == user.id)
    )
    picked = (
        await db.scalars(
            select(WikiInterestAnswer.selected_options)
            .join(WikiInterestCard, WikiInterestAnswer.card_id == WikiInterestCard.id)
            .where(WikiInterestCard.user_id == user.id)
        )
    ).all()
    cats = [wikipedia.ensure_category_prefix(c) for c in interests or []]
    for options in picked:
        cats.extend(wikipedia.ensure_category_prefix(o) for o in options or [])
    return list(dict.fromkeys(c for c in cats if c))


async def _categories_to_ask(db: AsyncSession, user: User, interests: list[str]) -> list[str]:
    """Categories that should get a new "pick sub-topics" question."""
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(
                WikiInterestCard.parent_category,
                WikiInterestCard.status,
                WikiInterestCard.created_at,
            ).where(WikiInterestCard.user_id == user.id)
        )
    ).all()
    blocked = {
        r.parent_category
        for r in rows
        if r.status in ("unanswered", "answered") or now - r.created_at < SKIP_COOLDOWN
    }
    well_read = (
        await db.scalars(
            select(WikiCategoryRead.category_title).where(
                WikiCategoryRead.user_id == user.id,
                WikiCategoryRead.read_count >= wikipedia.DRILLDOWN_READ_THRESHOLD,
            )
        )
    ).all()
    candidates = [wikipedia.ensure_category_prefix(c) for c in [*interests, *well_read]]
    return [c for c in dict.fromkeys(candidates) if c not in blocked][:MAX_NEW_QUESTIONS]


def question_item(card: WikiInterestCard) -> dict:
    return {
        "id": str(card.id),
        "parent_category": card.parent_category,
        "options_display": [wikipedia.strip_category_prefix(o) for o in card.options or []],
    }


async def collect(db: AsyncSession, user: User) -> WikiFeed:
    # --- read ---------------------------------------------------------------
    interests = [
        wikipedia.ensure_category_prefix(c)
        for c in (
            await db.scalar(select(UserInterest.interests).where(UserInterest.user_id == user.id))
            or []
        )
    ]
    categories = await active_categories(db, user)
    cutoff = datetime.now(timezone.utc) - timedelta(days=EXCLUDE_DAYS)
    shown = set(
        (
            await db.scalars(
                select(WikipediaShown.article_title).where(
                    WikipediaShown.user_id == user.id, WikipediaShown.shown_at > cutoff
                )
            )
        ).all()
    )
    keyword_rows = (
        await db.scalars(
            select(ProjectKeyword.keywords)
            .join(Project, Project.id == ProjectKeyword.project_id)
            .where(Project.user_id == user.id)
        )
    ).all()
    terms = list(dict.fromkeys(t.strip() for kws in keyword_rows for t in kws if t and t.strip()))
    pending = (
        await db.scalars(
            select(WikiInterestCard)
            .where(WikiInterestCard.user_id == user.id, WikiInterestCard.status == "unanswered")
            .order_by(WikiInterestCard.created_at)
        )
    ).all()
    to_ask = await _categories_to_ask(db, user, interests)

    # --- fetch from Wikipedia in parallel ------------------------------------
    # Favour the most specific categories (sub-topics the user picked).
    browse = list(reversed(categories))[:INTEREST_CATEGORIES_PER_FEED]

    async def interest_articles() -> list[dict]:
        batches = await asyncio.gather(
            *(wikipedia.random_articles(c, 1, shown) for c in browse)
        )
        return [a for batch in batches for a in batch]

    async def project_articles() -> list[dict]:
        found = await asyncio.gather(*(wikipedia.fetch_summary(t) for t in terms[:6]))
        out = []
        for term, summary in zip(terms, found, strict=False):
            if summary and summary["title"] not in shown:
                out.append({**summary, "source_term": term})
        return out[:PROJECT_MAX_CARDS]

    async def subcategory_options() -> list[tuple[str, list[str]]]:
        options = await asyncio.gather(*(wikipedia.top_subcategories(c) for c in to_ask))
        return [(c, o) for c, o in zip(to_ask, options, strict=True) if o]

    from_interests, from_projects, new_questions = await asyncio.gather(
        _within_budget(interest_articles(), []),
        _within_budget(project_articles(), []),
        _within_budget(subcategory_options(), []),
    )

    # --- write back -------------------------------------------------------------
    now = datetime.now(timezone.utc)
    feed = WikiFeed()
    seen: set[str] = set()
    for article, source_term in [
        *((a, wikipedia.strip_category_prefix(a["source_category"])) for a in from_interests),
        *((a, a["source_term"]) for a in from_projects),
    ]:
        if article["title"] in seen:
            continue
        seen.add(article["title"])
        card_id = uuid.uuid4()
        db.add(
            WikipediaShown(
                id=card_id, user_id=user.id, article_title=article["title"], shown_at=now
            )
        )
        feed.articles.append({**article, "id": str(card_id), "source_term": source_term})
        if "source_category" in article:
            await db.execute(
                insert(WikiCategoryRead)
                .values(
                    user_id=user.id,
                    category_title=article["source_category"],
                    read_count=1,
                    updated_at=now,
                )
                .on_conflict_do_update(
                    index_elements=["user_id", "category_title"],
                    set_={"read_count": WikiCategoryRead.read_count + 1, "updated_at": now},
                )
            )
    created = []
    for parent, options in new_questions:
        card = WikiInterestCard(
            user_id=user.id, parent_category=parent, options=options, status="unanswered",
            created_at=now,
        )
        db.add(card)
        created.append(card)
    await db.commit()
    feed.questions = [question_item(c) for c in [*pending, *created]]
    return feed


async def _owned_question(db: AsyncSession, user: User, card_id: str) -> WikiInterestCard:
    card = await db.scalar(
        select(WikiInterestCard).where(
            WikiInterestCard.id == parse_uuid(card_id), WikiInterestCard.user_id == user.id
        )
    )
    if card is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Question not found."}
        )
    return card


@router.post("/interest-questions/{card_id}/answer")
async def answer_interest_question(
    card_id: str,
    body: WikiInterestAnswerSubmit,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    card = await _owned_question(db, user, card_id)
    if card.status != "unanswered":
        return {"ok": True}
    valid = list(card.options or [])
    by_display = {wikipedia.strip_category_prefix(o): o for o in valid}
    resolved = [by_display.get(s) or (s if s in valid else None) for s in body.selected_options]
    resolved = [r for r in dict.fromkeys(resolved) if r]
    if not resolved:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid", "message": "Pick at least one of the options."},
        )
    db.add(WikiInterestAnswer(card_id=card.id, selected_options=resolved))
    card.status = "answered"
    await db.commit()
    return {"ok": True}


@router.patch("/interest-questions/{card_id}/skip")
async def skip_interest_question(
    card_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    card = await _owned_question(db, user, card_id)
    if card.status == "unanswered":
        await db.execute(
            update(WikiInterestCard).where(WikiInterestCard.id == card.id).values(status="skipped")
        )
        await db.commit()
    return {"ok": True}
