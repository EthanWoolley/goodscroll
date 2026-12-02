"""Server-sent events: tell a signed-in app that new cards are ready.

Each open `/events` stream subscribes a queue for its user. Background jobs call
`publish()` when they finish. The broker lives in process memory, so run one
API instance (or move this onto Postgres LISTEN/NOTIFY before scaling out).
"""

import asyncio
import uuid
from collections import defaultdict


class Broker:
    def __init__(self) -> None:
        self._subs: dict[uuid.UUID, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, user_id: uuid.UUID) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subs[user_id].add(queue)
        return queue

    def unsubscribe(self, user_id: uuid.UUID, queue: asyncio.Queue) -> None:
        subs = self._subs.get(user_id)
        if subs is None:
            return
        subs.discard(queue)
        if not subs:
            self._subs.pop(user_id, None)

    def publish(self, user_id: uuid.UUID, event: str, data: dict) -> None:
        for queue in list(self._subs.get(user_id, ())):
            try:
                queue.put_nowait((event, data))
            except asyncio.QueueFull:
                pass  # a stalled client misses events; it refetches on reconnect

    def subscriber_count(self, user_id: uuid.UUID) -> int:
        return len(self._subs.get(user_id, ()))


broker = Broker()
