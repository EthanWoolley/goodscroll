"""In-memory rate limits for the auth endpoints.

Sliding window per key. One API instance is assumed; with several instances
each enforces its own limit, which is still a useful brake on guessing.
"""

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from backend.config import get_settings


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str) -> None:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            retry = int(hits[0] + self.window - now) + 1
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "rate_limited",
                    "message": "Too many attempts. Wait a few minutes and try again.",
                },
                headers={"Retry-After": str(retry)},
            )
        hits.append(now)

    def reset(self) -> None:
        self._hits.clear()


def client_ip(request: Request) -> str:
    """The caller's address, for rate limits.

    Behind a proxy every request comes from the proxy, so the real address is
    in X-Forwarded-For. Clients can put anything at the start of that header,
    so count FORWARDED_HOPS entries in from the right (each proxy appends the
    address it saw). With no proxy (FORWARDED_HOPS=0) the header is ignored.
    """
    hops = get_settings().forwarded_hops
    forwarded = request.headers.get("x-forwarded-for")
    if hops > 0 and forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return parts[-hops] if len(parts) >= hops else parts[0]
    return request.client.host if request.client else "unknown"


login_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
signup_limiter = RateLimiter(limit=10, window_seconds=60 * 60)
reset_limiter = RateLimiter(limit=5, window_seconds=15 * 60)
ai_limiter = RateLimiter(limit=60, window_seconds=60 * 60)


def reset_all() -> None:
    for limiter in (login_limiter, signup_limiter, reset_limiter, ai_limiter):
        limiter.reset()
