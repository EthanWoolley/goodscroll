"""Deterministic stand-in for Claude, for tests and demos without spending tokens.

Enabled with GOODSCROLL_FAKE_LLM=1. A key is still required (any non-empty
string works) so the app's key flow is exercised; a key starting with "bad" is
treated as invalid.

The fake judges a project complete once it has 6 or more answers, so the full
loop (first round, a follow-up round, completion, document) takes two rounds.
"""

import re

from backend.services import llm

COMPLETE_AFTER_ANSWERS = 6


class FakeBackend:
    def __init__(self, fail_on: set[str] | None = None):
        self.calls: list[str] = []
        self.fail_on = fail_on or set()

    def _check(self, name: str, api_key: str) -> None:
        self.calls.append(name)
        if api_key.startswith("bad"):
            raise llm.LLMError(
                "Anthropic rejected your API key. Check it in Settings.",
                code="anthropic_key_invalid",
                status_code=400,
            )
        if name in self.fail_on:
            raise llm.LLMError("The fake AI was told to fail.", code="ai_error")

    async def structured(self, *, name, api_key, system, prompt, schema, max_tokens, effort):
        self._check(name, api_key)
        title = _field(prompt, "Title") or "your project"
        learning = "Project type: Learning" in prompt
        if name == "questions":
            return {"questions": _questions(title, 1, 4)}
        if name == "evaluation":
            answers = prompt.count("\nA: ") + prompt.startswith("A: ")
            want_more = "asked for more questions" in prompt
            if answers >= COMPLETE_AFTER_ANSWERS and not want_more:
                return {"status": "complete", "questions": [], "knowledge_gaps": []}
            start = answers + 1
            return {
                "status": "continue",
                "questions": _questions(title, start, 3),
                "knowledge_gaps": ["Spaced repetition"] if learning else [],
            }
        if name == "flashcards":
            return {
                "flashcards": [
                    {
                        "question": f"Flashcard {i} about {title}?",
                        "answer": f"Answer {i}.",
                        "topic": "Basics",
                    }
                    for i in range(1, 6)
                ]
            }
        if name == "keywords":
            words = [w for w in re.findall(r"[A-Za-z]{4,}", title)][:2]
            return {"terms": words or ["Productivity"]}
        if name == "document":
            qa = [line for line in prompt.splitlines() if line.startswith(("Q: ", "A: "))]
            body = "\n".join(f"- {line}" for line in qa) or "- Nothing yet."
            return {
                "title": f"{title}: brief",
                "markdown": f"# {title}\n\n## What you told me\n\n{body}\n\n## Next steps\n\n"
                "- [TODO: first step]\n",
            }
        raise llm.LLMError(f"Fake backend has no answer for {name}")

    async def web_snippet(self, *, api_key, prompt):
        self._check("web_snippet", api_key)
        topic = re.search(r'"([^"]+)"', prompt)
        name = topic.group(1) if topic else "this topic"
        return llm.Snippet(
            text=f"{name} is explained here in a few plain sentences for testing.",
            sources=[{"url": "https://example.com/explainer", "title": "Example explainer"}],
        )

    async def check_key(self, api_key: str) -> None:
        self._check("check_key", api_key)


def _field(prompt: str, name: str) -> str | None:
    match = re.search(rf"^{name}: (.+)$", prompt, re.M)
    return match.group(1).strip() if match else None


def _questions(title: str, start: int, count: int) -> list[dict]:
    out = []
    for i in range(start, start + count):
        if i % 2:
            out.append(
                {
                    "type": "multiple_choice",
                    "question": f"Question {i} about {title}: which fits best?",
                    "options": ["Option A", "Option B", "Option C"],
                }
            )
        else:
            out.append(
                {"type": "open_ended", "question": f"Question {i} about {title}?", "options": []}
            )
    return out
