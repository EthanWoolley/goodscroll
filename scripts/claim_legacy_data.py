#!/usr/bin/env python3
"""Give data from before accounts existed to a real account.

The accounts migration assigns pre-existing projects, feeds and interests to a
placeholder user (legacy@goodscroll.invalid) that can't sign in. Sign up in the
app, then run:

    python scripts/claim_legacy_data.py you@example.com

The placeholder's rows move to your account and the placeholder is deleted.
"""

import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import create_async_engine

from backend.config import get_settings
from backend.db.models import (
    Project,
    RssFeed,
    User,
    UserInterest,
    WikiCategoryRead,
    WikiInterestCard,
    WikipediaShown,
)

LEGACY_EMAIL = "legacy@goodscroll.invalid"


async def claim(email: str) -> None:
    engine = create_async_engine(get_settings().database_url)
    async with engine.begin() as conn:
        legacy = await conn.scalar(select(User.id).where(User.email == LEGACY_EMAIL))
        target = await conn.scalar(select(User.id).where(User.email == email.strip().lower()))
        if legacy is None:
            print("No legacy data to claim.")
            return
        if target is None:
            print(f"No account with email {email}. Sign up in the app first.")
            sys.exit(1)
        # Interests and category reads are keyed by user, so the new account's
        # own rows win; drop the legacy copies that would clash.
        if await conn.scalar(select(UserInterest.user_id).where(UserInterest.user_id == target)):
            await conn.execute(delete(UserInterest).where(UserInterest.user_id == legacy))
        mine = select(WikiCategoryRead.category_title).where(WikiCategoryRead.user_id == target)
        await conn.execute(
            delete(WikiCategoryRead).where(
                WikiCategoryRead.user_id == legacy, WikiCategoryRead.category_title.in_(mine)
            )
        )
        mine_urls = select(RssFeed.url).where(RssFeed.user_id == target)
        await conn.execute(
            delete(RssFeed).where(RssFeed.user_id == legacy, RssFeed.url.in_(mine_urls))
        )
        for model in (
            Project,
            RssFeed,
            UserInterest,
            WikiCategoryRead,
            WikiInterestCard,
            WikipediaShown,
        ):
            await conn.execute(
                update(model).where(model.user_id == legacy).values(user_id=target)
            )
        await conn.execute(delete(User).where(User.id == legacy))
    await engine.dispose()
    print(f"Moved legacy data to {email}.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    asyncio.run(claim(sys.argv[1]))
