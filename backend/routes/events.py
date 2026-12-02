"""GET /events: a server-sent event stream of updates for the signed-in user.

Events: cards_ready, project_complete, project_updated, document_ready,
document_failed. Each carries JSON with at least `project_id`. A comment line
goes out every 15 seconds so proxies don't close an idle connection.
"""

import asyncio
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import User
from backend.db.session import get_db
from backend.events import broker
from backend.security import current_user

router = APIRouter(tags=["events"])

KEEPALIVE_SECONDS = 15


def format_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/events")
async def events(
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = user.id
    # Give the database connection back now; the stream may stay open for hours.
    await db.close()
    queue = broker.subscribe(user_id)

    async def stream():
        try:
            yield format_event("ready", {})
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event, data = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_SECONDS)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield format_event(event, data)
        finally:
            broker.unsubscribe(user_id, queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
