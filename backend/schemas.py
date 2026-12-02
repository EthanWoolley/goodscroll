"""Request and response bodies for the API."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

ProjectType = Literal["creating", "learning"]


def _strip(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=200)


class UserOut(BaseModel):
    id: str
    email: str
    ai_consent: bool
    onboarded: bool
    created_at: str


class AuthOut(BaseModel):
    token: str
    user: UserOut


class UserUpdate(BaseModel):
    ai_consent: bool | None = None
    onboarded: bool | None = None


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class ResetRequest(BaseModel):
    email: str = Field(max_length=320)


class ResetConfirm(BaseModel):
    email: str = Field(max_length=320)
    code: str = Field(max_length=20)
    new_password: str = Field(max_length=200)


class AccountDelete(BaseModel):
    password: str = Field(max_length=200)


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=8000)
    project_type: ProjectType
    end_goal: str | None = Field(default=None, max_length=2000)
    deadline: str | None = Field(default=None, max_length=40)
    known_tasks: str | None = Field(default=None, max_length=4000)

    @field_validator("title", "description")
    @classmethod
    def _required_text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v

    @field_validator("end_goal", "deadline", "known_tasks")
    @classmethod
    def _optional_text(cls, v: str | None) -> str | None:
        return _strip(v)


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=8000)
    end_goal: str | None = Field(default=None, max_length=2000)
    deadline: str | None = Field(default=None, max_length=40)
    known_tasks: str | None = Field(default=None, max_length=4000)


class ProjectOut(BaseModel):
    id: str
    title: str
    description: str
    project_type: str
    end_goal: str | None
    deadline: str | None
    known_tasks: str | None
    status: str
    last_error: str | None
    pending_cards: int = 0
    answered_cards: int = 0
    has_document: bool = False
    created_at: str


class CardOut(BaseModel):
    id: str
    project_id: str
    type: str
    question: str
    options: list[str] | None
    answer: str | None = None
    topic: str | None = None
    source_url: str | None = None
    status: str
    round: int
    created_at: str


class AnswerIn(BaseModel):
    card_id: str
    answer: str = Field(min_length=1, max_length=8000)


class AnswersSubmit(BaseModel):
    answers: list[AnswerIn] = Field(min_length=1, max_length=50)


class AnswersResult(BaseModel):
    status: str
    remaining: int


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


class FlashcardResponseIn(BaseModel):
    card_id: str
    response: Literal["knew", "partly", "didnt_know"]


class ContextOut(BaseModel):
    context: str
    project_title: str | None = None
    is_override: bool = False


class ContextUpdate(BaseModel):
    context: str = Field(max_length=50000)


class DocumentOut(BaseModel):
    id: str
    title: str
    content: str
    created_at: str


class DocumentState(BaseModel):
    document: DocumentOut | None
    generating: bool
    error: str | None = None


# ---------------------------------------------------------------------------
# Feed sources
# ---------------------------------------------------------------------------


class InterestsSubmit(BaseModel):
    interests: list[Annotated[str, Field(max_length=80)]] = Field(max_length=30)


class RssFeedAdd(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class RssFeedOut(BaseModel):
    id: str
    url: str
    title: str | None
    created_at: str


class WikiInterestAnswerSubmit(BaseModel):
    selected_options: list[str] = Field(min_length=1, max_length=20)


class SavedIn(BaseModel):
    item_type: Literal["question", "rss", "wikipedia", "snippet"]
    ref_id: str = Field(min_length=1, max_length=2000)
    title: str = Field(max_length=1000)
    body: str | None = Field(default=None, max_length=4000)
    url: str | None = Field(default=None, max_length=2000)
    image_url: str | None = Field(default=None, max_length=2000)
    project_id: str | None = None
    project_title: str | None = Field(default=None, max_length=200)


class SavedOut(BaseModel):
    id: str
    item_type: str
    ref_id: str
    title: str
    body: str | None = None
    url: str | None = None
    image_url: str | None = None
    project_id: str | None = None
    project_title: str | None = None
    created_at: str


class FeedItemOut(BaseModel):
    """One card in the combined feed. `source` says which fields are set.

    question: project question or flashcard (project_id, type, question, ...)
    snippet: short explainer pushed for a knowledge gap (title, summary, url)
    completion: a project has enough context (project_id, project_title)
    rss: an article from a connected feed (title, summary, url, feed_source)
    wikipedia: an article matched to interests or projects (title, extract, url)
    wikipedia_interest_question: pick sub-topics of an interest (options)
    """

    source: str
    id: str
    saved: bool = False
    project_id: str | None = None
    project_title: str | None = None
    type: str | None = None
    question: str | None = None
    options: list[str] | None = None
    status: str | None = None
    round: int | None = None
    created_at: str | None = None
    answer: str | None = None
    topic: str | None = None
    title: str | None = None
    summary: str | None = None
    url: str | None = None
    published_at: str | None = None
    feed_source: str | None = None
    image_url: str | None = None
    extract: str | None = None
    source_term: str | None = None
    thumbnail_url: str | None = None
    wiki_interest_card_id: str | None = None
    parent_category: str | None = None
