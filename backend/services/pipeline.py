"""Background jobs that drive each project's agent.

Routes schedule these with FastAPI's BackgroundTasks so the request returns at
once. Each job opens its own database session, does the slow AI work, saves the
result and publishes an event so the app can refresh.

A project's `status` is the lock: a job only starts after a route has moved the
project to "generating" with `claim()`, which succeeds for exactly one caller.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.db.models import (
    Answer,
    Card,
    Project,
    ProjectContextOverride,
    ProjectDocument,
    ProjectKeyword,
)
from backend.db.session import async_session
from backend.events import broker
from backend.services import agent, llm

log = logging.getLogger(__name__)

QUESTION_TYPES = ("multiple_choice", "open_ended")
GENERIC_ERROR = "Something went wrong generating cards. Tap retry."

# Document jobs in flight, and the last failure per project (this process only).
_document_jobs: set[uuid.UUID] = set()
_document_errors: dict[uuid.UUID, str] = {}


def brief_for(project: Project) -> agent.ProjectBrief:
    return agent.ProjectBrief(
        title=project.title,
        project_type=project.project_type,
        description=project.description,
        end_goal=project.end_goal,
        deadline=project.deadline,
        known_tasks=project.known_tasks,
    )


async def project_context(db: AsyncSession, project_id: uuid.UUID) -> tuple[str, bool]:
    """The text the agent works from, and whether the user has overridden it."""
    override = await db.scalar(
        select(ProjectContextOverride.context).where(
            ProjectContextOverride.project_id == project_id
        )
    )
    if override:
        return override, True
    rows = (
        await db.execute(
            select(Card.question, Answer.answer)
            .join(Card, Answer.card_id == Card.id)
            .where(Answer.project_id == project_id)
            .order_by(Answer.created_at, Card.created_at)
        )
    ).all()
    return agent.build_qa_history([{"question": q, "answer": a} for q, a in rows]), False


async def claim(db: AsyncSession, project_id: uuid.UUID, from_statuses: tuple[str, ...]) -> bool:
    """Move a project to "generating" if it is in one of `from_statuses`."""
    result = await db.execute(
        update(Project)
        .where(Project.id == project_id, Project.status.in_(from_statuses))
        .values(status="generating", last_error=None)
        .returning(Project.id)
    )
    await db.commit()
    return result.first() is not None


INTERRUPTED_ERROR = "Generation was interrupted. Tap retry."


async def recover_interrupted() -> int:
    """At startup, fail any project left "generating" by a previous process.

    Jobs run inside the API process, so after a restart nothing is working on
    them. Moving them to "error" lets the user retry instead of waiting forever.
    """
    async with async_session() as db:
        result = await db.execute(
            update(Project)
            .where(Project.status == "generating")
            .values(status="error", last_error=INTERRUPTED_ERROR)
            .returning(Project.id)
        )
        await db.commit()
        count = len(result.all())
    if count:
        log.warning("Marked %d interrupted project(s) as failed", count)
    return count


def _new_card(project_id: uuid.UUID, q: dict, round_number: int, created_at: datetime) -> Card:
    return Card(
        id=uuid.uuid4(),
        project_id=project_id,
        type=q["type"],
        question=q["question"],
        options=q.get("options"),
        status="unanswered",
        round=round_number,
        created_at=created_at,
    )


def _stamps(now: datetime, count: int) -> list[datetime]:
    """Distinct, increasing timestamps so cards keep the order they were written in."""
    return [now + timedelta(microseconds=i) for i in range(count)]


async def _fail(
    db: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID, message: str
) -> None:
    # Takes ids, not the Project: rollback expires loaded objects.
    await db.rollback()
    await db.execute(
        update(Project).where(Project.id == project_id).values(status="error", last_error=message)
    )
    await db.commit()
    broker.publish(
        user_id,
        "project_updated",
        {"project_id": str(project_id), "status": "error", "error": message},
    )


async def run_generation(project_id: uuid.UUID, api_key: str, *, want_more: bool = False) -> None:
    """Generate the next set of questions, or mark the project complete."""
    async with async_session() as db:
        project = await db.get(Project, project_id)
        if project is None or project.status != "generating":
            return
        user_id = project.user_id
        try:
            brief = brief_for(project)
            asked = await db.scalar(
                select(func.count())
                .select_from(Card)
                .where(Card.project_id == project_id, Card.type.in_(QUESTION_TYPES))
            )
            now = datetime.now(timezone.utc)
            if not asked:
                questions = await agent.first_questions(brief, api_key)
                for q, ts in zip(questions, _stamps(now, len(questions)), strict=True):
                    db.add(_new_card(project_id, q, 1, ts))
                project.status = "active"
                await db.commit()
                broker.publish(
                    user_id, "cards_ready", {"project_id": str(project_id), "count": len(questions)}
                )
                await _refresh_keywords(db, project, api_key)
                return

            last_round = await db.scalar(
                select(func.max(Card.round)).where(Card.project_id == project_id)
            )
            next_round = (last_round or 1) + 1
            context, _ = await project_context(db, project_id)
            result = await agent.evaluate(
                brief, context, next_round, api_key, want_more=want_more
            )

            if result["status"] == "complete":
                project.status = "complete"
                project.completed_at = now
                project.completion_dismissed_at = None
                await db.commit()
                broker.publish(user_id, "project_complete", {"project_id": str(project_id)})
                if project.project_type == "learning":
                    await _ensure_flashcards(db, project, brief, context, api_key)
                return

            questions = result["questions"]
            for q, ts in zip(questions, _stamps(now, len(questions)), strict=True):
                db.add(_new_card(project_id, q, next_round, ts))
            project.status = "active"
            await db.commit()
            broker.publish(
                user_id,
                "cards_ready",
                {"project_id": str(project_id), "count": len(result["questions"])},
            )
            if project.project_type == "learning":
                await _add_snippets(db, project, brief, result["knowledge_gaps"], api_key)
                if next_round >= 3:
                    await _ensure_flashcards(db, project, brief, context, api_key)
        except llm.LLMError as exc:
            await _fail(db, project_id, user_id, exc.message)
        except Exception:
            log.exception("Card generation failed for project %s", project_id)
            await _fail(db, project_id, user_id, GENERIC_ERROR)


async def _refresh_keywords(db: AsyncSession, project: Project, api_key: str) -> None:
    """Search terms used to match Wikipedia articles to the project. Best effort."""
    snapshot = f"{project.title}\n{project.description}"
    existing = await db.get(ProjectKeyword, project.id)
    if existing and existing.description_snapshot == snapshot:
        return
    try:
        terms = await agent.keywords(brief_for(project), api_key)
    except Exception as exc:
        log.info("Keyword extraction failed for %s: %s", project.id, exc)
        return
    now = datetime.now(timezone.utc)
    if existing:
        existing.keywords, existing.generated_at = terms, now
        existing.description_snapshot = snapshot
    else:
        db.add(
            ProjectKeyword(
                project_id=project.id,
                keywords=terms,
                generated_at=now,
                description_snapshot=snapshot,
            )
        )
    await db.commit()


async def _ensure_flashcards(
    db: AsyncSession, project: Project, brief: agent.ProjectBrief, context: str, api_key: str
) -> None:
    """Learning projects get one set of flashcards. Best effort."""
    has = await db.scalar(
        select(Card.id).where(Card.project_id == project.id, Card.type == "flashcard").limit(1)
    )
    if has:
        return
    try:
        cards = await agent.flashcards(brief, context, api_key)
    except Exception as exc:
        log.info("Flashcard generation failed for %s: %s", project.id, exc)
        return
    now = datetime.now(timezone.utc)
    for c, ts in zip(cards, _stamps(now, len(cards)), strict=True):
        db.add(
            Card(
                project_id=project.id,
                type="flashcard",
                question=c["question"],
                answer=c["answer"],
                topic=c["topic"],
                status="unanswered",
                round=1,
                created_at=ts,
            )
        )
    await db.commit()
    if cards:
        broker.publish(
            project.user_id, "cards_ready", {"project_id": str(project.id), "count": len(cards)}
        )


async def _add_snippets(
    db: AsyncSession,
    project: Project,
    brief: agent.ProjectBrief,
    gaps: list[str],
    api_key: str,
) -> None:
    """Explainer cards for knowledge gaps the agent spotted. Best effort."""
    if not gaps:
        return
    seen = set(
        (
            await db.scalars(
                select(Card.topic).where(Card.project_id == project.id, Card.type == "snippet")
            )
        ).all()
    )
    added = 0
    for gap in gaps:
        if gap in seen:
            continue
        try:
            result = await agent.snippet(
                brief, gap, api_key, use_web=get_settings().web_snippets
            )
        except Exception as exc:
            log.info("Snippet for %r failed: %s", gap, exc)
            continue
        if not result:
            continue
        db.add(
            Card(
                project_id=project.id,
                type="snippet",
                question=result["title"],
                answer=result["body"],
                topic=gap,
                source_url=result["url"],
                status="unanswered",
                round=1,
                created_at=datetime.now(timezone.utc),
            )
        )
        added += 1
    if added:
        await db.commit()
        broker.publish(
            project.user_id, "cards_ready", {"project_id": str(project.id), "count": added}
        )


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


def document_job_state(project_id: uuid.UUID) -> tuple[bool, str | None]:
    return project_id in _document_jobs, _document_errors.get(project_id)


def start_document_job(project_id: uuid.UUID) -> bool:
    """Mark a document job as running. False if one is already running."""
    if project_id in _document_jobs:
        return False
    _document_jobs.add(project_id)
    _document_errors.pop(project_id, None)
    return True


async def run_document(project_id: uuid.UUID, api_key: str) -> None:
    try:
        async with async_session() as db:
            project = await db.get(Project, project_id)
            if project is None:
                return
            user_id = project.user_id
            try:
                context, _ = await project_context(db, project_id)
                doc = await agent.document(brief_for(project), context, api_key)
                db.add(
                    ProjectDocument(
                        project_id=project_id,
                        title=doc["title"],
                        content=doc["markdown"],
                        created_at=datetime.now(timezone.utc),
                    )
                )
                await db.commit()
                broker.publish(user_id, "document_ready", {"project_id": str(project_id)})
            except llm.LLMError as exc:
                _document_errors[project_id] = exc.message
                broker.publish(
                    user_id,
                    "document_failed",
                    {"project_id": str(project_id), "error": exc.message},
                )
            except Exception:
                log.exception("Document generation failed for %s", project_id)
                _document_errors[project_id] = "Couldn't write the document. Try again."
                broker.publish(
                    user_id,
                    "document_failed",
                    {"project_id": str(project_id), "error": _document_errors[project_id]},
                )
    finally:
        _document_jobs.discard(project_id)
