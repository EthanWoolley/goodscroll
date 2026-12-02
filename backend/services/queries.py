"""Queries shared by the project and feed routes."""

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import Card, FlashcardResponse, Project, User

QUESTION_TYPES = ("multiple_choice", "open_ended")

# How long until a flashcard comes back, by how well the user knew it.
REVIEW_AFTER = {
    "knew": timedelta(days=7),
    "partly": timedelta(days=1),
    "didnt_know": timedelta(minutes=10),
}


def parse_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise not_found() from None


def not_found(what: str = "Project") -> HTTPException:
    return HTTPException(
        status_code=404, detail={"code": "not_found", "message": f"{what} not found."}
    )


async def owned_project(db: AsyncSession, user: User, project_id: str) -> Project:
    project = await db.scalar(
        select(Project).where(Project.id == parse_uuid(project_id), Project.user_id == user.id)
    )
    if project is None:
        raise not_found()
    return project


async def owned_card(db: AsyncSession, project: Project, card_id: str) -> Card:
    card = await db.scalar(
        select(Card).where(Card.id == parse_uuid(card_id), Card.project_id == project.id)
    )
    if card is None:
        raise not_found("Card")
    return card


async def due_cards(db: AsyncSession, project_ids: list[uuid.UUID]) -> list[Card]:
    """Cards waiting for the user across `project_ids`.

    That is: question cards not yet answered (skipped ones first), unread
    snippets, and flashcards that are new or due for review.
    """
    if not project_ids:
        return []
    now = datetime.now(timezone.utc)
    open_cards = (
        await db.scalars(
            select(Card)
            .where(
                Card.project_id.in_(project_ids),
                Card.status.in_(("unanswered", "skipped")),
                Card.type.in_(QUESTION_TYPES + ("snippet",)),
            )
            .order_by((Card.status == "skipped").desc(), Card.created_at, Card.id)
        )
    ).all()

    latest = (
        select(FlashcardResponse.card_id, FlashcardResponse.next_review_at)
        .ext(distinct_on(FlashcardResponse.card_id))
        .order_by(FlashcardResponse.card_id, FlashcardResponse.created_at.desc())
        .subquery()
    )
    flashcards = (
        await db.execute(
            select(Card, latest.c.next_review_at)
            .outerjoin(latest, latest.c.card_id == Card.id)
            .where(Card.project_id.in_(project_ids), Card.type == "flashcard")
            .order_by(Card.created_at, Card.id)
        )
    ).all()
    # A flashcard with no response yet is new, so it's due.
    due = [card for card, next_review in flashcards if next_review is None or next_review <= now]
    return list(open_cards) + due
