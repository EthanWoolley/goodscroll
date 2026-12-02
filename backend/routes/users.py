"""The user's interest categories."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import User, UserInterest
from backend.db.session import get_db
from backend.schemas import InterestsSubmit
from backend.security import current_user
from backend.services.wikipedia import (
    CATEGORY_TO_INTEREST,
    INTEREST_TO_CATEGORY,
    strip_category_prefix,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/interests/options")
async def interest_options():
    return list(INTEREST_TO_CATEGORY)


@router.get("/interests")
async def get_interests(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    row = await db.get(UserInterest, user.id)
    return [
        CATEGORY_TO_INTEREST.get(c) or strip_category_prefix(c)
        for c in (row.interests if row else [])
    ]


@router.post("/interests")
async def post_interests(
    body: InterestsSubmit, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    labels = list(dict.fromkeys(i.strip() for i in body.interests if i and i.strip()))
    categories = [
        INTEREST_TO_CATEGORY.get(label, f"Category:{label.replace(' ', '_')}") for label in labels
    ]
    now = datetime.now(timezone.utc)
    await db.execute(
        insert(UserInterest)
        .values(user_id=user.id, interests=categories, updated_at=now)
        .on_conflict_do_update(
            index_elements=["user_id"], set_={"interests": categories, "updated_at": now}
        )
    )
    await db.commit()
    return {"ok": True}
