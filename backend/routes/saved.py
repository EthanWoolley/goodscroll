"""Cards the user saved for later."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import SavedItem, User
from backend.db.session import get_db
from backend.schemas import SavedIn, SavedOut
from backend.security import current_user
from backend.services.queries import parse_uuid

router = APIRouter(prefix="/saved", tags=["saved"])

PAYLOAD_FIELDS = ("title", "body", "url", "image_url", "project_id", "project_title")


def saved_out(row: SavedItem) -> SavedOut:
    p = row.payload or {}
    return SavedOut(
        id=str(row.id),
        item_type=row.item_type,
        ref_id=row.ref_id,
        created_at=row.created_at.isoformat(),
        title=p.get("title") or "",
        **{k: p.get(k) for k in PAYLOAD_FIELDS if k != "title"},
    )


@router.get("", response_model=list[SavedOut])
async def list_saved(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(
            select(SavedItem)
            .where(SavedItem.user_id == user.id)
            .order_by(SavedItem.created_at.desc())
        )
    ).all()
    return [saved_out(r) for r in rows]


@router.post("", response_model=SavedOut, status_code=201)
async def save_item(
    body: SavedIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    for link in (body.url, body.image_url):
        if link and not link.startswith(("http://", "https://")):
            raise HTTPException(
                status_code=422, detail={"code": "invalid", "message": "Links must be http(s)."}
            )
    payload = {k: getattr(body, k) for k in PAYLOAD_FIELDS}
    await db.execute(
        insert(SavedItem)
        .values(
            user_id=user.id,
            item_type=body.item_type,
            ref_id=body.ref_id,
            payload=payload,
            created_at=datetime.now(timezone.utc),
        )
        .on_conflict_do_nothing(constraint="uq_saved_items_ref")
    )
    await db.commit()
    row = await db.scalar(
        select(SavedItem).where(
            SavedItem.user_id == user.id,
            SavedItem.item_type == body.item_type,
            SavedItem.ref_id == body.ref_id,
        )
    )
    return saved_out(row)


@router.delete("/{saved_id}")
async def delete_saved(
    saved_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        delete(SavedItem).where(SavedItem.id == parse_uuid(saved_id), SavedItem.user_id == user.id)
    )
    await db.commit()
    if result.rowcount == 0:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "Saved item not found."}
        )
    return {"ok": True}
