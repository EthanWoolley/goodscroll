"""The one place GoodScroll talks to Claude.

Every call needs an Anthropic key. Users bring their own (the app sends it in
the X-Anthropic-Key header); the server's ANTHROPIC_API_KEY is only used when
ALLOW_SERVER_KEY is on.

Two call shapes cover everything the app does:

- `structured()` returns JSON that matches a schema (questions, evaluations,
  flashcards, keywords, documents).
- `web_snippet()` lets Claude search the web and write a short explainer, and
  returns the text with the sources it used.

Set GOODSCROLL_FAKE_LLM=1 to swap in deterministic canned answers
(backend/services/fake_llm.py) for local demos and end-to-end tests.
"""

import json
import logging
import os
from dataclasses import dataclass, field

import anthropic

from backend.config import get_settings

log = logging.getLogger(__name__)

# Models that accept server-side refusal fallbacks (fallbacks="default").
_FALLBACK_MODELS = ("claude-fable-5", "claude-opus-5", "claude-sonnet-5-5")
# Models older than these reject output_config.effort or web_search_20260209.
_LEGACY_PREFIXES = ("claude-3", "claude-haiku-4", "claude-sonnet-4-5", "claude-opus-4-5")


class LLMError(Exception):
    """An AI call failed in a way the user should hear about.

    `code` is stable and the app switches on it; `message` is shown to people.
    """

    status_code = 502
    code = "ai_error"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code


class MissingKeyError(LLMError):
    status_code = 400
    code = "anthropic_key_missing"

    def __init__(self) -> None:
        super().__init__("Add your Anthropic API key in Settings to generate cards.")


@dataclass
class Snippet:
    text: str
    sources: list[dict] = field(default_factory=list)


def resolve_key(header_key: str | None) -> str:
    key = (header_key or "").strip()
    if key:
        return key
    settings = get_settings()
    if settings.allow_server_key and os.getenv("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    raise MissingKeyError()


def _model() -> str:
    return get_settings().anthropic_model


def _is_legacy(model: str) -> bool:
    return model.startswith(_LEGACY_PREFIXES)


def _supports_fallbacks(model: str) -> bool:
    return model.startswith(_FALLBACK_MODELS)


def _translate(exc: Exception) -> LLMError:
    """Map SDK errors to messages a user can act on."""
    if isinstance(exc, anthropic.AuthenticationError):
        return LLMError(
            "Anthropic rejected your API key. Check it in Settings.",
            code="anthropic_key_invalid",
            status_code=400,
        )
    if isinstance(exc, anthropic.PermissionDeniedError):
        return LLMError(
            "Your Anthropic key does not have access to this model.",
            code="anthropic_key_forbidden",
            status_code=400,
        )
    if isinstance(exc, anthropic.RateLimitError):
        return LLMError(
            "Your Anthropic account is rate limited. Try again in a minute.",
            code="anthropic_rate_limited",
            status_code=429,
        )
    if isinstance(exc, anthropic.BadRequestError):
        text = str(exc).lower()
        if "credit" in text or "billing" in text:
            return LLMError(
                "Your Anthropic account is out of credit. Top it up in the Anthropic Console.",
                code="anthropic_no_credit",
                status_code=402,
            )
        log.warning("Anthropic rejected a request: %s", exc)
        return LLMError("The AI request was rejected. Please try again.", status_code=502)
    if isinstance(exc, (anthropic.APIConnectionError, anthropic.InternalServerError)):
        return LLMError(
            "Couldn't reach Anthropic. Try again shortly.",
            code="anthropic_unavailable",
            status_code=503,
        )
    if isinstance(exc, anthropic.APIStatusError):
        log.warning("Anthropic API error %s: %s", exc.status_code, exc)
        return LLMError("The AI service returned an error. Try again shortly.", status_code=502)
    log.exception("Unexpected AI error", exc_info=exc)
    return LLMError("Something went wrong talking to the AI. Try again shortly.")


def _text_of(message) -> str:
    return "".join(b.text for b in message.content if getattr(b, "type", None) == "text").strip()


def _check_stop(message) -> None:
    if message.stop_reason == "refusal":
        raise LLMError(
            "Claude declined to answer this one. Try rewording your project.",
            code="ai_refused",
            status_code=422,
        )
    if message.stop_reason == "max_tokens":
        raise LLMError("The AI response was cut short. Try again.", code="ai_truncated")


class AnthropicBackend:
    async def structured(
        self,
        *,
        name: str,
        api_key: str,
        system: str,
        prompt: str,
        schema: dict,
        max_tokens: int,
        effort: str,
    ) -> dict:
        model = _model()
        output_config: dict = {"format": {"type": "json_schema", "schema": schema}}
        if not _is_legacy(model):
            output_config["effort"] = effort
        kwargs = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": output_config,
        }
        if _supports_fallbacks(model):
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["fallbacks"] = "default"
        try:
            async with anthropic.AsyncAnthropic(api_key=api_key, timeout=180.0) as client:
                stream_api = (
                    client.beta.messages if "betas" in kwargs else client.messages
                )
                async with stream_api.stream(**kwargs) as stream:
                    message = await stream.get_final_message()
        except anthropic.AnthropicError as exc:
            raise _translate(exc) from exc
        _check_stop(message)
        raw = _text_of(message)
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            log.warning("%s: model returned invalid JSON: %r", name, raw[:200])
            raise LLMError("The AI returned something unreadable. Try again.") from exc

    async def web_snippet(self, *, api_key: str, prompt: str) -> Snippet:
        model = _model()
        if _is_legacy(model):
            raise LLMError("Web snippets need a newer model.", code="ai_unsupported")
        messages: list = [{"role": "user", "content": prompt}]
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 2}]
        try:
            async with anthropic.AsyncAnthropic(api_key=api_key, timeout=180.0) as client:
                message = None
                # pause_turn means the server paused a long search; send it back to resume.
                for _ in range(3):
                    message = await client.messages.create(
                        model=model,
                        max_tokens=4096,
                        messages=messages,
                        tools=tools,
                        output_config={"effort": "low"},
                    )
                    if message.stop_reason != "pause_turn":
                        break
                    messages = [
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": message.content},
                    ]
        except anthropic.AnthropicError as exc:
            raise _translate(exc) from exc
        _check_stop(message)
        sources: list[dict] = []
        for block in message.content:
            if getattr(block, "type", None) != "web_search_tool_result":
                continue
            results = getattr(block, "content", None)
            if isinstance(results, list):  # an error result is a single object
                for r in results:
                    url = getattr(r, "url", None)
                    if url:
                        sources.append({"url": url, "title": getattr(r, "title", "") or url})
        return Snippet(text=_text_of(message), sources=sources)

    async def check_key(self, api_key: str) -> None:
        try:
            async with anthropic.AsyncAnthropic(api_key=api_key, timeout=20.0) as client:
                await client.models.retrieve(_model())
        except anthropic.AnthropicError as exc:
            raise _translate(exc) from exc


_override = None


def set_backend(backend) -> None:
    """Replace the AI backend (tests only). Pass None to restore the default."""
    global _override
    _override = backend


def _backend():
    if _override is not None:
        return _override
    if get_settings().fake_llm:
        from backend.services.fake_llm import FakeBackend

        return FakeBackend()
    return AnthropicBackend()


async def structured(
    *,
    name: str,
    api_key: str,
    system: str,
    prompt: str,
    schema: dict,
    max_tokens: int = 8000,
    effort: str = "low",
) -> dict:
    return await _backend().structured(
        name=name,
        api_key=api_key,
        system=system,
        prompt=prompt,
        schema=schema,
        max_tokens=max_tokens,
        effort=effort,
    )


async def web_snippet(*, api_key: str, prompt: str) -> Snippet:
    return await _backend().web_snippet(api_key=api_key, prompt=prompt)


async def check_key(api_key: str) -> None:
    await _backend().check_key(api_key)
