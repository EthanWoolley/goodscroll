import dataclasses

from starlette.requests import Request

from backend import ratelimit
from backend.config import get_settings


def request(forwarded: str | None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": ("10.0.0.1", 1234)})


def hops(monkeypatch, n):
    patched = dataclasses.replace(get_settings(), forwarded_hops=n)
    monkeypatch.setattr(ratelimit, "get_settings", lambda: patched)


def test_header_ignored_without_a_proxy(monkeypatch):
    hops(monkeypatch, 0)
    assert ratelimit.client_ip(request("1.2.3.4")) == "10.0.0.1"


def test_spoofed_entries_on_the_left_are_ignored(monkeypatch):
    hops(monkeypatch, 1)
    assert ratelimit.client_ip(request("6.6.6.6, 1.2.3.4")) == "1.2.3.4"
    assert ratelimit.client_ip(request("1.2.3.4")) == "1.2.3.4"
    assert ratelimit.client_ip(request(None)) == "10.0.0.1"
    hops(monkeypatch, 2)
    assert ratelimit.client_ip(request("6.6.6.6, 1.2.3.4, 172.16.0.9")) == "1.2.3.4"
