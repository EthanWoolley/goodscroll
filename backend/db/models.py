"""SQLAlchemy models.

Every row belongs to a user, either directly (a `user_id` column) or through a
project. Foreign keys cascade on delete, so deleting a user or project removes
everything that hangs off it.

Alembic is the source of truth for the schema. Change a model here, then add a
migration; `tests/test_migrations.py` fails if the two drift apart.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def _ts(nullable: bool = False) -> Mapped:
    """A timestamp column. Required ones default to now; optional ones to NULL."""
    return mapped_column(
        DateTime(timezone=True), nullable=nullable, default=None if nullable else utcnow
    )


def _user_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )


def _project_fk(primary_key: bool = False) -> Mapped[uuid.UUID]:
    return mapped_column(
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        primary_key=primary_key,
        index=not primary_key,
    )


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    # Set when the user agrees that their answers are sent to Anthropic.
    ai_consent_at: Mapped[datetime | None] = _ts(nullable=True)
    onboarded_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts()


class AuthSession(Base):
    """A signed-in device. The token itself is never stored, only its SHA-256."""

    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _user_fk()
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_used_at: Mapped[datetime] = _ts()


class PasswordResetCode(Base):
    __tablename__ = "password_reset_codes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _user_fk()
    code_hash: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = _ts(nullable=True)


# ---------------------------------------------------------------------------
# Projects and their cards
# ---------------------------------------------------------------------------


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _user_fk()
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    project_type: Mapped[str] = mapped_column(Text, nullable=False)
    end_goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline: Mapped[str | None] = mapped_column(Text, nullable=True)
    known_tasks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # active | generating | complete | error
    status: Mapped[str] = mapped_column(Text, nullable=False, default="generating")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = _ts(nullable=True)
    completion_dismissed_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts()


class Card(Base):
    """A card generated for a project.

    type is one of multiple_choice, open_ended, flashcard or snippet. A snippet
    is a short piece of learning content pushed when the agent spots a gap;
    `question` holds its title, `answer` its body and `source_url` its source.
    """

    __tablename__ = "cards"
    __table_args__ = (Index("ix_cards_project_status", "project_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    topic: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # unanswered | skipped | answered | read
    status: Mapped[str] = mapped_column(Text, nullable=False, default="unanswered")
    round: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = _ts()


class Answer(Base):
    __tablename__ = "answers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    card_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("cards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = _project_fk()
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _ts()


class FlashcardResponse(Base):
    __tablename__ = "flashcard_responses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    card_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("cards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = _project_fk()
    response: Mapped[str] = mapped_column(Text, nullable=False)
    next_review_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts()


class ProjectKeyword(Base):
    __tablename__ = "project_keywords"

    project_id: Mapped[uuid.UUID] = _project_fk(primary_key=True)
    keywords: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    generated_at: Mapped[datetime] = _ts()
    description_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProjectContextOverride(Base):
    __tablename__ = "project_context_overrides"

    project_id: Mapped[uuid.UUID] = _project_fk(primary_key=True)
    context: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = _ts()


class ProjectDocument(Base):
    """A document generated on request from a project's answers. Kept as history."""

    __tablename__ = "project_documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = _project_fk()
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Feed sources and per-user feed state
# ---------------------------------------------------------------------------


class UserInterest(Base):
    __tablename__ = "user_interests"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    interests: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    updated_at: Mapped[datetime] = _ts()


class RssFeed(Base):
    __tablename__ = "rss_feeds"
    __table_args__ = (UniqueConstraint("user_id", "url", name="uq_rss_feeds_user_url"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _user_fk()
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts()


class WikipediaShown(Base):
    __tablename__ = "wikipedia_shown"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _user_fk()
    article_title: Mapped[str] = mapped_column(Text, nullable=False)
    shown_at: Mapped[datetime] = _ts()


class WikiInterestCard(Base):
    __tablename__ = "wiki_interest_cards"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _user_fk()
    parent_category: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="unanswered")
    created_at: Mapped[datetime] = _ts()


class WikiInterestAnswer(Base):
    __tablename__ = "wiki_interest_answers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    card_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("wiki_interest_cards.id", ondelete="CASCADE"), nullable=False
    )
    selected_options: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    created_at: Mapped[datetime] = _ts()


class WikiCategoryRead(Base):
    __tablename__ = "wiki_category_reads"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    category_title: Mapped[str] = mapped_column(Text, primary_key=True)
    read_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = _ts()


class SavedItem(Base):
    """Any feed card the user saved for later, stored as a snapshot.

    item_type is the feed source (question, rss, wikipedia, snippet). ref_id is
    the card or article id it came from, so saving twice is a no-op.
    """

    __tablename__ = "saved_items"
    __table_args__ = (
        UniqueConstraint("user_id", "item_type", "ref_id", name="uq_saved_items_ref"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _user_fk()
    item_type: Mapped[str] = mapped_column(Text, nullable=False)
    ref_id: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _ts()
