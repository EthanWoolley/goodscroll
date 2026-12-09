"""The Anthropic wrapper, with the SDK client replaced by a recorder."""

import dataclasses
from types import SimpleNamespace as NS

import anthropic
import httpx2 as httpx
import pytest

from backend.config import get_settings
from backend.services import llm


class Recorder:
    """Stands in for anthropic.AsyncAnthropic. `replies` are returned in order."""

    def __init__(self, replies=None, error=None):
        self.replies = list(replies or [])
        self.error = error
        self.calls: list[tuple[str, dict]] = []
        self.keys: list[str] = []

    def __call__(self, api_key, timeout):
        self.keys.append(api_key)
        recorder = self

        class Stream:
            def __init__(self, kwargs):
                self.kwargs = kwargs

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def get_final_message(self):
                return recorder._reply()

        class Messages:
            def __init__(self, path):
                self.path = path

            def stream(self, **kwargs):
                recorder.calls.append((f"{self.path}.stream", kwargs))
                if recorder.error:
                    raise recorder.error
                return Stream(kwargs)

            async def create(self, **kwargs):
                recorder.calls.append((f"{self.path}.create", kwargs))
                if recorder.error:
                    raise recorder.error
                return recorder._reply()

        class Models:
            async def retrieve(self, model):
                recorder.calls.append(("models.retrieve", {"model": model}))
                if recorder.error:
                    raise recorder.error

        class Client:
            messages = Messages("messages")
            beta = NS(messages=Messages("beta.messages"))
            models = Models()

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

        return Client()

    def _reply(self):
        return self.replies.pop(0)


def message(*blocks, stop="end_turn"):
    return NS(content=list(blocks), stop_reason=stop)


def text(t):
    return NS(type="text", text=t)


@pytest.fixture
def sdk(monkeypatch):
    def install(**kw):
        rec = Recorder(**kw)
        monkeypatch.setattr(anthropic, "AsyncAnthropic", rec)
        return rec

    llm.set_backend(None)
    yield install


def use_settings(monkeypatch, **changes):
    patched = dataclasses.replace(get_settings(), **changes)
    monkeypatch.setattr(llm, "get_settings", lambda: patched)


async def call_structured(**over):
    args = dict(
        name="questions",
        api_key="sk-user",
        system="sys",
        prompt="hello",
        schema={"type": "object"},
        max_tokens=1000,
        effort="low",
    )
    args.update(over)
    return await llm.structured(**args)


async def test_structured_request_shape_and_thinking_blocks_skipped(sdk):
    rec = sdk(replies=[message(NS(type="thinking", thinking="hmm"), text('{"a": 1}'))])
    assert await call_structured() == {"a": 1}
    assert rec.keys == ["sk-user"]
    path, kwargs = rec.calls[0]
    assert path == "beta.messages.stream"
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["output_config"] == {
        "format": {"type": "json_schema", "schema": {"type": "object"}},
        "effort": "low",
    }
    assert kwargs["betas"] == ["server-side-fallback-2026-07-01"]
    assert kwargs["fallbacks"] == "default"
    assert kwargs["system"] == "sys"
    assert kwargs["messages"] == [{"role": "user", "content": "hello"}]


async def test_legacy_model_gets_plain_request(sdk, monkeypatch):
    use_settings(monkeypatch, anthropic_model="claude-sonnet-4-5")
    rec = sdk(replies=[message(text("{}"))])
    await call_structured()
    path, kwargs = rec.calls[0]
    assert path == "messages.stream"
    assert "betas" not in kwargs and "fallbacks" not in kwargs
    assert "effort" not in kwargs["output_config"]


@pytest.mark.parametrize(
    "stop, code",
    [("refusal", "ai_refused"), ("max_tokens", "ai_truncated")],
)
async def test_stop_reasons(sdk, stop, code):
    sdk(replies=[message(text("{}"), stop=stop)])
    with pytest.raises(llm.LLMError) as err:
        await call_structured()
    assert err.value.code == code


async def test_invalid_json(sdk):
    sdk(replies=[message(text("not json"))])
    with pytest.raises(llm.LLMError, match="unreadable"):
        await call_structured()


def _status_error(cls, status, body="error"):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(status, request=request, json={"error": {"message": body}})
    return cls(body, response=response, body=None)


@pytest.mark.parametrize(
    "error, code, status",
    [
        (lambda: _status_error(anthropic.AuthenticationError, 401), "anthropic_key_invalid", 400),
        (
            lambda: _status_error(anthropic.PermissionDeniedError, 403),
            "anthropic_key_forbidden",
            400,
        ),
        (lambda: _status_error(anthropic.RateLimitError, 429), "anthropic_rate_limited", 429),
        (
            lambda: _status_error(anthropic.BadRequestError, 400, "Your credit balance is too low"),
            "anthropic_no_credit",
            402,
        ),
        (lambda: _status_error(anthropic.InternalServerError, 500), "anthropic_unavailable", 503),
        (
            lambda: anthropic.APIConnectionError(
                request=httpx.Request("POST", "https://api.anthropic.com")
            ),
            "anthropic_unavailable",
            503,
        ),
    ],
)
async def test_error_translation(sdk, error, code, status):
    sdk(error=error())
    with pytest.raises(llm.LLMError) as err:
        await call_structured()
    assert (err.value.code, err.value.status_code) == (code, status)


async def test_web_snippet_collects_sources_and_resumes_pause(sdk):
    paused = message(text("Searching"), stop="pause_turn")
    final = message(
        NS(type="server_tool_use", id="x"),
        NS(
            type="web_search_tool_result",
            content=[NS(url="https://a.example", title="A"), NS(url="https://b.example", title="")],
        ),
        text("Short answer."),
    )
    rec = sdk(replies=[paused, final])
    snippet = await llm.web_snippet(api_key="sk-user", prompt="explain")
    assert snippet.text == "Short answer."
    assert snippet.sources == [
        {"url": "https://a.example", "title": "A"},
        {"url": "https://b.example", "title": "https://b.example"},
    ]
    assert len(rec.calls) == 2
    second = rec.calls[1][1]
    assert second["tools"][0]["type"] == "web_search_20260209"
    assert second["messages"][1]["role"] == "assistant"


async def test_web_search_error_result_is_tolerated(sdk):
    rec = sdk(
        replies=[
            message(
                NS(type="web_search_tool_result", content=NS(error_code="unavailable")), text("x")
            )
        ]
    )
    snippet = await llm.web_snippet(api_key="k", prompt="p")
    assert snippet.sources == [] and snippet.text == "x"
    assert len(rec.calls) == 1


async def test_check_key(sdk):
    rec = sdk()
    await llm.check_key("sk-user")
    assert rec.calls == [("models.retrieve", {"model": "claude-opus-5-5"})]
    sdk(error=_status_error(anthropic.AuthenticationError, 401))
    with pytest.raises(llm.LLMError) as err:
        await llm.check_key("bad")
    assert err.value.code == "anthropic_key_invalid"


def test_resolve_key(monkeypatch):
    assert llm.resolve_key("  sk-abc ") == "sk-abc"
    with pytest.raises(llm.MissingKeyError):
        llm.resolve_key(None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-server")
    with pytest.raises(llm.MissingKeyError):
        llm.resolve_key("")  # server key is off unless ALLOW_SERVER_KEY
    use_settings(monkeypatch, allow_server_key=True)
    assert llm.resolve_key("") == "sk-server"
