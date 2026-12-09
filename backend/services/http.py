"""Shared HTTP client for Wikipedia and RSS.

One client per process keeps connection pools warm. Tests swap the transport
with `set_transport` so no request leaves the machine.
"""

import httpx2 as httpx

from backend.config import get_settings

_client: httpx.AsyncClient | None = None
_transport: httpx.AsyncBaseTransport | None = None

DEFAULT_TIMEOUT = httpx.Timeout(6.0, connect=4.0)


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=DEFAULT_TIMEOUT,
            headers={"User-Agent": get_settings().wikipedia_user_agent},
            transport=_transport,
            follow_redirects=False,
        )
    return _client


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    """Route every outbound request through `transport` (tests only)."""
    global _client, _transport
    _transport = transport
    _client = None


async def close_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None
