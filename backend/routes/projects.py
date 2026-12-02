"""Projects, their cards and the question loop.

Slow AI work runs in background jobs (backend/services/pipeline.py). Routes
that start one return straight away with the project in status "generating";
the app hears about the result over /events or by polling the project.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import (
    Answer,
    Card,
    FlashcardResponse,
    Project,
    ProjectContextOverride,
    ProjectDocument,
    User,
)
from backend.db.session import get_db
from backend.ratelimit import ai_limiter
from backend.schemas import (
    AnswersResult,
    AnswersSubmit,
    CardOut,
    ContextOut,
    ContextUpdate,
    DocumentOut,
    DocumentState,
    FlashcardResponseIn,
    NoteIn,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
)
from backend.security import anthropic_key, current_user, require_ai_consent
from backend.services import llm, pipeline
from backend.services.queries import (
    QUESTION_TYPES,
    REVIEW_AFTER,
    due_cards,
    owned_card,
    owned_project,
    parse_uuid,
)

router = APIRouter(prefix="/projects", tags=["projects"])


def card_out(row: Card) -> CardOut:
    return CardOut(
        id=str(row.id),
        project_id=str(row.project_id),
        type=row.type,
        question=row.question,
        options=list(row.options) if row.options else None,
        answer=row.answer,
        topic=row.topic,
        source_url=row.source_url,
        status=row.status,
        round=row.round,
        created_at=row.created_at.isoformat(),
    )


async def project_out(db: AsyncSession, project: Project) -> ProjectOut:
    pending = len(await due_cards(db, [project.id]))
    answered = await db.scalar(
        select(func.count()).select_from(Answer).where(Answer.project_id == project.id)
    )
    has_document = await db.scalar(
        select(ProjectDocument.id).where(ProjectDocument.project_id == project.id).limit(1)
    )
    return ProjectOut(
        id=str(project.id),
        title=project.title,
        description=project.description,
        project_type=project.project_type,
        end_goal=project.end_goal,
        deadline=project.deadline,
        known_tasks=project.known_tasks,
        status=project.status,
        last_error=project.last_error,
        pending_cards=pending,
        answered_cards=answered or 0,
        has_document=has_document is not None,
        created_at=project.created_at.isoformat(),
    )


def _ai_key(request: Request, user: User) -> str:
    """The user's Anthropic key for a request that will call the AI."""
    require_ai_consent(user)
    key = llm.resolve_key(anthropic_key(request))
    ai_limiter.hit(f"user:{user.id}")
    return key


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": "conflict", "message": message})


async def _maybe_advance(
    db: AsyncSession, project: Project, background: BackgroundTasks, key: str | None
) -> None:
    """Start the next round once every question in the current one is dealt with.

    Skipped cards don't hold the round up, but a round where everything was
    skipped doesn't trigger new questions either: there's nothing new to go on.
    """
    if key is None or project.status != "active":
        return
    remaining = await db.scalar(
        select(func.count())
        .select_from(Card)
        .where(
            Card.project_id == project.id,
            Card.status == "unanswered",
            Card.type.in_(QUESTION_TYPES),
        )
    )
    if remaining:
        return
    last_round = await db.scalar(
        select(func.max(Card.round)).where(
            Card.project_id == project.id, Card.type.in_(QUESTION_TYPES)
        )
    )
    answered_this_round = await db.scalar(
        select(func.count())
        .select_from(Card)
        .where(
            Card.project_id == project.id,
            Card.round == last_round,
            Card.status == "answered",
            Card.type.in_(QUESTION_TYPES),
        )
    )
    if not answered_this_round:
        return
    if await pipeline.claim(db, project.id, ("active",)):
        project.status = "generating"
        background.add_task(pipeline.run_generation, project.id, key)


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


@router.get("", response_model=list[ProjectOut])
async def list_projects(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(
            select(Project).where(Project.user_id == user.id).order_by(Project.created_at.desc())
        )
    ).all()
    return [await project_out(db, r) for r in rows]


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(
    body: ProjectCreate,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    key = _ai_key(request, user)
    project = Project(
        id=uuid.uuid4(),
        user_id=user.id,
        title=body.title,
        description=body.description,
        project_type=body.project_type,
        end_goal=body.end_goal,
        deadline=body.deadline,
        known_tasks=body.known_tasks,
        status="generating",
        created_at=datetime.now(timezone.utc),
    )
    db.add(project)
    await db.commit()
    background.add_task(pipeline.run_generation, project.id, key)
    return await project_out(db, project)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    return await project_out(db, await owned_project(db, user, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: str,
    body: ProjectUpdate,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await owned_project(db, user, project_id)
    for field in ("title", "description"):
        value = getattr(body, field)
        if value is not None:
            if not value.strip():
                raise HTTPException(
                    status_code=422,
                    detail={"code": "invalid", "message": f"{field.title()} can't be blank."},
                )
            setattr(project, field, value.strip())
    for field in ("end_goal", "deadline", "known_tasks"):
        if field in body.model_fields_set:
            value = getattr(body, field)
            setattr(project, field, value.strip() or None if value else None)
    await db.commit()
    return await project_out(db, project)


@router.delete("/{project_id}")
async def delete_project(
    project_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    project = await owned_project(db, user, project_id)
    await db.execute(delete(Project).where(Project.id == project.id))
    await db.commit()
    return {"ok": True}


@router.post("/{project_id}/retry", response_model=ProjectOut)
async def retry_project(
    project_id: str,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Run card generation again after it failed."""
    project = await owned_project(db, user, project_id)
    key = _ai_key(request, user)
    if not await pipeline.claim(db, project.id, ("error",)):
        raise _conflict("This project isn't in an error state.")
    await db.refresh(project)
    background.add_task(pipeline.run_generation, project.id, key)
    return await project_out(db, project)


@router.post("/{project_id}/more-questions", response_model=ProjectOut)
async def more_questions(
    project_id: str,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Ask the agent for another round, even if it thinks it has enough."""
    project = await owned_project(db, user, project_id)
    key = _ai_key(request, user)
    if not await pipeline.claim(db, project.id, ("active", "complete", "error")):
        raise _conflict("Questions are already being generated.")
    await db.refresh(project)
    background.add_task(pipeline.run_generation, project.id, key, want_more=True)
    return await project_out(db, project)


@router.post("/{project_id}/completion/dismiss")
async def dismiss_completion(
    project_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    project = await owned_project(db, user, project_id)
    project.completion_dismissed_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Cards and answers
# ---------------------------------------------------------------------------


@router.get("/{project_id}/cards", response_model=list[CardOut])
async def get_cards(
    project_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    project = await owned_project(db, user, project_id)
    return [card_out(c) for c in await due_cards(db, [project.id])]


@router.post("/{project_id}/answers", response_model=AnswersResult)
async def submit_answers(
    project_id: str,
    body: AnswersSubmit,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await owned_project(db, user, project_id)
    key = _ai_key(request, user)
    now = datetime.now(timezone.utc)
    ids = [parse_uuid(a.card_id) for a in body.answers]
    cards = {
        c.id: c
        for c in (
            await db.scalars(
                select(Card).where(
                    Card.id.in_(ids),
                    Card.project_id == project.id,
                    Card.type.in_(QUESTION_TYPES),
                )
            )
        ).all()
    }
    if len(cards) != len(set(ids)):
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Card not found."}
        )
    for a, card_id in zip(body.answers, ids, strict=True):
        card = cards[card_id]
        if card.status == "answered":
            continue  # answering twice (a retry after a dropped connection) is harmless
        db.add(
            Answer(card_id=card.id, project_id=project.id, answer=a.answer.strip(), created_at=now)
        )
        card.status = "answered"
    await db.commit()
    await _maybe_advance(db, project, background, key)
    remaining = await db.scalar(
        select(func.count())
        .select_from(Card)
        .where(
            Card.project_id == project.id,
            Card.status == "unanswered",
            Card.type.in_(QUESTION_TYPES),
        )
    )
    return AnswersResult(status=project.status, remaining=remaining or 0)


@router.patch("/{project_id}/cards/{card_id}/skip")
async def skip_card(
    project_id: str,
    card_id: str,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await owned_project(db, user, project_id)
    card = await owned_card(db, project, card_id)
    if card.type in QUESTION_TYPES and card.status == "unanswered":
        card.status = "skipped"
        await db.commit()
        key = anthropic_key(request)
        if key and user.ai_consent_at:
            await _maybe_advance(db, project, background, key)
    return {"ok": True}


@router.post("/{project_id}/cards/{card_id}/read")
async def mark_read(
    project_id: str,
    card_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark a snippet card as read so it leaves the feed."""
    project = await owned_project(db, user, project_id)
    card = await owned_card(db, project, card_id)
    if card.type == "snippet":
        card.status = "read"
        await db.commit()
    return {"ok": True}


@router.post("/{project_id}/flashcard-response")
async def submit_flashcard_response(
    project_id: str,
    body: FlashcardResponseIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await owned_project(db, user, project_id)
    card = await owned_card(db, project, body.card_id)
    if card.type != "flashcard":
        raise HTTPException(
            status_code=400, detail={"code": "invalid", "message": "Card is not a flashcard."}
        )
    now = datetime.now(timezone.utc)
    db.add(
        FlashcardResponse(
            card_id=card.id,
            project_id=project.id,
            response=body.response,
            next_review_at=now + REVIEW_AFTER[body.response],
            created_at=now,
        )
    )
    await db.commit()
    return {"ok": True, "next_review_at": (now + REVIEW_AFTER[body.response]).isoformat()}


@router.post("/{project_id}/notes")
async def add_note(
    project_id: str,
    body: NoteIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Something the user wants the agent to know, outside any question."""
    project = await owned_project(db, user, project_id)
    now = datetime.now(timezone.utc)
    card = Card(
        project_id=project.id,
        type="note",
        question="Note from the user",
        status="answered",
        round=0,
        created_at=now,
    )
    db.add(card)
    await db.flush()
    db.add(Answer(card_id=card.id, project_id=project.id, answer=body.text.strip(), created_at=now))
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Context and documents
# ---------------------------------------------------------------------------


@router.get("/{project_id}/context", response_model=ContextOut)
async def get_context(
    project_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    project = await owned_project(db, user, project_id)
    context, is_override = await pipeline.project_context(db, project.id)
    return ContextOut(context=context, project_title=project.title, is_override=is_override)


@router.put("/{project_id}/context", response_model=ContextOut)
async def put_context(
    project_id: str,
    body: ContextUpdate,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await owned_project(db, user, project_id)
    now = datetime.now(timezone.utc)
    existing = await db.get(ProjectContextOverride, project.id)
    if existing:
        await db.execute(
            update(ProjectContextOverride)
            .where(ProjectContextOverride.project_id == project.id)
            .values(context=body.context, updated_at=now)
        )
    else:
        db.add(ProjectContextOverride(project_id=project.id, context=body.context, updated_at=now))
    await db.commit()
    return ContextOut(context=body.context, project_title=project.title, is_override=True)


@router.delete("/{project_id}/context/override")
async def delete_context_override(
    project_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    project = await owned_project(db, user, project_id)
    await db.execute(
        delete(ProjectContextOverride).where(ProjectContextOverride.project_id == project.id)
    )
    await db.commit()
    return {"ok": True}


async def _document_state(db: AsyncSession, project: Project) -> DocumentState:
    doc = await db.scalar(
        select(ProjectDocument)
        .where(ProjectDocument.project_id == project.id)
        .order_by(ProjectDocument.created_at.desc())
        .limit(1)
    )
    generating, error = pipeline.document_job_state(project.id)
    return DocumentState(
        document=DocumentOut(
            id=str(doc.id),
            title=doc.title,
            content=doc.content,
            created_at=doc.created_at.isoformat(),
        )
        if doc
        else None,
        generating=generating,
        error=error,
    )


@router.get("/{project_id}/document", response_model=DocumentState)
async def get_document(
    project_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    return await _document_state(db, await owned_project(db, user, project_id))


@router.post("/{project_id}/document", response_model=DocumentState, status_code=202)
async def generate_document(
    project_id: str,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    project = await owned_project(db, user, project_id)
    key = _ai_key(request, user)
    answered = await db.scalar(
        select(func.count()).select_from(Answer).where(Answer.project_id == project.id)
    )
    override = await db.get(ProjectContextOverride, project.id)
    if not answered and override is None:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "not_enough_context",
                "message": "Answer a few questions first so there's something to write up.",
            },
        )
    if pipeline.start_document_job(project.id):
        background.add_task(pipeline.run_document, project.id, key)
    return await _document_state(db, project)
