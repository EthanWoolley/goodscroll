"""GET /feed: the combined, interleaved feed for the signed-in user.

Order follows the spec's priorities:
1. completion cards (a project has enough context, a document is ready to write)
2. skipped project questions, oldest first
3. everything else interleaved: project questions, flashcards and snippets,
   with an RSS article every fifth card and Wikipedia cards spaced through.
"""

import asyncio

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import Card, Project, ProjectDocument, RssFeed, SavedItem, User
from backend.db.session import get_db
from backend.routes import wikipedia as wiki_routes
from backend.schemas import FeedItemOut
from backend.security import current_user
from backend.services import rss
from backend.services.queries import due_cards

router = APIRouter(tags=["feed"])

FEED_LIMIT = 60
SKIPPED_CAP = 10
RSS_EVERY = 5
WIKI_ARTICLE_SPACING = 3
WIKI_QUESTION_SPACING = 4


def _card_item(card: Card, project_title: str) -> FeedItemOut:
    if card.type == "snippet":
        return FeedItemOut(
            source="snippet",
            id=str(card.id),
            project_id=str(card.project_id),
            project_title=project_title,
            title=card.question,
            summary=card.answer,
            url=card.source_url,
            topic=card.topic,
            created_at=card.created_at.isoformat(),
        )
    return FeedItemOut(
        source="question",
        id=str(card.id),
        project_id=str(card.project_id),
        project_title=project_title,
        type=card.type,
        question=card.question,
        options=list(card.options) if card.options else None,
        status=card.status,
        round=card.round,
        created_at=card.created_at.isoformat(),
        answer=card.answer,
        topic=card.topic,
    )


def _round_robin(groups: list[list[FeedItemOut]]) -> list[FeedItemOut]:
    out: list[FeedItemOut] = []
    i = 0
    while any(i < len(g) for g in groups):
        out.extend(g[i] for g in groups if i < len(g))
        i += 1
    return out


@router.get("/feed", response_model=list[FeedItemOut])
async def get_feed(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    projects = (
        await db.scalars(
            select(Project).where(Project.user_id == user.id).order_by(Project.created_at)
        )
    ).all()
    titles = {p.id: p.title for p in projects}

    # 1. Completion cards for finished projects with no document yet.
    with_documents = set(
        (
            await db.scalars(
                select(ProjectDocument.project_id).where(ProjectDocument.project_id.in_(titles))
            )
        ).all()
    )
    completions = [
        FeedItemOut(
            source="completion",
            id=f"completion-{p.id}",
            project_id=str(p.id),
            project_title=p.title,
            title=p.title,
        )
        for p in projects
        if p.status == "complete"
        and p.completion_dismissed_at is None
        and p.id not in with_documents
    ]

    # 2 and 3. Project cards: skipped first, then a fair mix across projects.
    cards = await due_cards(db, list(titles))
    skipped = [c for c in cards if c.status == "skipped"][:SKIPPED_CAP]
    skipped_ids = {c.id for c in skipped}
    by_project: dict = {}
    for c in cards:
        if c.id not in skipped_ids and c.status != "skipped":
            by_project.setdefault(c.project_id, []).append(_card_item(c, titles[c.project_id]))
    project_items = [_card_item(c, titles[c.project_id]) for c in skipped] + _round_robin(
        list(by_project.values())
    )

    # Other sources. Wikipedia and RSS fetch over the network in parallel.
    feeds = (
        await db.execute(select(RssFeed.url, RssFeed.title).where(RssFeed.user_id == user.id))
    ).all()
    saved_refs = set(
        (
            await db.execute(
                select(SavedItem.item_type, SavedItem.ref_id).where(SavedItem.user_id == user.id)
            )
        ).all()
    )
    rss_task = asyncio.create_task(rss.fetch_many([(f.url, f.title) for f in feeds]))
    wiki = await wiki_routes.collect(db, user)
    rss_entries = await rss_task

    rss_items = [
        FeedItemOut(
            source="rss",
            id=e["id"],
            title=e["title"],
            summary=e["summary"],
            url=e["url"],
            published_at=e["published_at"],
            feed_source=e["source"],
            image_url=e.get("image_url"),
        )
        for e in rss_entries
    ]
    wiki_items = [
        FeedItemOut(
            source="wikipedia",
            id=a["id"],
            title=a["title"],
            extract=a["extract"],
            url=a["url"],
            source_term=a["source_term"],
            thumbnail_url=a.get("thumbnail_url"),
        )
        for a in wiki.articles
    ]
    wiki_questions = [
        FeedItemOut(
            source="wikipedia_interest_question",
            id=q["id"],
            wiki_interest_card_id=q["id"],
            parent_category=q["parent_category"],
            title=q["parent_category"].removeprefix("Category:").replace("_", " "),
            question="Which of these topics interest you most?",
            options=q["options_display"],
        )
        for q in wiki.questions
    ]

    # Interleave.
    result: list[FeedItemOut] = list(completions)
    queues = {"p": project_items, "r": rss_items, "w": wiki_items, "q": wiki_questions}
    idx = dict.fromkeys(queues, 0)
    since_question = WIKI_QUESTION_SPACING
    since_article = 0

    def take(name: str) -> bool:
        if idx[name] < len(queues[name]):
            result.append(queues[name][idx[name]])
            idx[name] += 1
            return True
        return False

    while len(result) < FEED_LIMIT:
        position = len(result) + 1
        if position % RSS_EVERY == 0 and take("r"):
            pass
        elif since_question >= WIKI_QUESTION_SPACING and take("q"):
            since_question = -1
        elif since_article >= WIKI_ARTICLE_SPACING and take("w"):
            since_article = -1
        elif not (take("p") or take("w") or take("q") or take("r")):
            break
        since_question += 1
        since_article += 1

    for item in result:
        item.saved = (item.source, item.id) in saved_refs
    return result[:FEED_LIMIT]
