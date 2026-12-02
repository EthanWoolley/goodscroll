"""The per-project agent: prompts and the calls that use them.

Nothing here touches the database. `backend/services/pipeline.py` loads the
project, calls these functions and stores what comes back.

Prompt text is wrapped with backslash continuations to stay under the line
limit. The backslashes keep each string identical to how it reads; keep them if
you reflow a prompt.
"""

import logging
from dataclasses import dataclass

from backend.services import llm, wikipedia
from backend.services.wikipedia import truncate_text

log = logging.getLogger(__name__)

MAX_ROUNDS = 8


@dataclass
class ProjectBrief:
    """What the agent knows about a project before any questions are answered."""

    title: str
    project_type: str
    description: str
    end_goal: str | None = None
    deadline: str | None = None
    known_tasks: str | None = None

    def render(self) -> str:
        kind = "Learning" if self.project_type == "learning" else "Creating"
        lines = [
            f"Title: {self.title}",
            f"Project type: {kind}",
            f"Description: {self.description}",
        ]
        if self.end_goal:
            lines.append(f"End goal: {self.end_goal}")
        lines.append(f"Deadline: {self.deadline or 'Ongoing'}")
        if self.known_tasks:
            lines.append(f"Known tasks: {self.known_tasks}")
        return "\n".join(lines)


def build_qa_history(rows: list[dict]) -> str:
    lines = []
    for r in rows:
        lines.append(f"Q: {r['question']}")
        lines.append(f"A: {r['answer']}")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

_QUESTION_ITEM = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["multiple_choice", "open_ended"]},
        "question": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["type", "question", "options"],
    "additionalProperties": False,
}

QUESTIONS_SCHEMA = {
    "type": "object",
    "properties": {"questions": {"type": "array", "items": _QUESTION_ITEM}},
    "required": ["questions"],
    "additionalProperties": False,
}

EVALUATION_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["complete", "continue"]},
        "questions": {"type": "array", "items": _QUESTION_ITEM},
        "knowledge_gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "questions", "knowledge_gaps"],
    "additionalProperties": False,
}

FLASHCARDS_SCHEMA = {
    "type": "object",
    "properties": {
        "flashcards": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "answer": {"type": "string"},
                    "topic": {"type": "string"},
                },
                "required": ["question", "answer", "topic"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["flashcards"],
    "additionalProperties": False,
}

KEYWORDS_SCHEMA = {
    "type": "object",
    "properties": {"terms": {"type": "array", "items": {"type": "string"}}},
    "required": ["terms"],
    "additionalProperties": False,
}

DOCUMENT_SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "markdown": {"type": "string"}},
    "required": ["title", "markdown"],
    "additionalProperties": False,
}

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

QUESTIONS_SYSTEM = """You are a project assistant inside a scrolling feed app. Given a \
project, write focused questions that pull out the most important information needed to \
make progress on it. People answer on their phone, one card at a time.

For a "Creating" project: ask questions that extract the user's existing knowledge, \
constraints, key decisions, and next steps.
For a "Learning" project: ask questions that assess current knowledge level, clarify what \
specifically they want to learn, and identify any deadlines or goals.

If the description is vague or missing details, ask for those details.

Write between 4 and 6 questions. Mix multiple choice and open ended. Multiple choice \
questions have 3 or 4 short options; open ended questions have an empty options list. Keep \
every question specific to this project and short enough to read at a glance. Do not ask \
generic questions."""

EVALUATION_SYSTEM = """You are a project assistant reviewing what a user has told you so \
far, to decide whether you have enough context or need to ask more.

For "Creating" projects, minimum sufficient context means: the user's goal is clear, key \
constraints or preferences are known, and there is at least one actionable next step implied.
For "Learning" projects, minimum sufficient context means: current knowledge level is clear, \
target topics are identified, and the learning goal or deadline is known.

If context is sufficient, set status to "complete" and leave questions empty.
Otherwise set status to "continue" and write 3 or 4 new questions that close the most \
important gaps. Never repeat a question already asked. Multiple choice questions have 3 or \
4 short options; open ended questions have an empty options list.

For Learning projects, list in knowledge_gaps up to 2 specific topics the user has said they \
don't understand yet and would benefit from a short explainer on. Use short topic names \
such as "Python list comprehensions". Leave knowledge_gaps empty for Creating projects."""

FLASHCARDS_SYSTEM = """You are a learning assistant. Based on a learning project and what the \
user has told you, write flashcards that test their knowledge of the topics they want to \
learn.

Write 5 flashcards. Each tests one specific, concrete piece of knowledge relevant to the \
project's learning goals. Keep answers to one or two sentences. Avoid vague or broad \
questions."""

KEYWORDS_SYSTEM = """Given a project, return 2 or 3 short search terms suitable for finding \
relevant Wikipedia articles. Focus on concrete topics, not verbs or generic words."""

DOCUMENT_SYSTEM_CREATING = """You turn what a user has told you about a project into the \
document they are working towards.

Work out the deliverable from the project's end goal and description: for example a \
README, a master CV, a structured prompt for a coding agent, a business plan or a project \
brief. If the end goal does not imply one, write a project brief with these sections: \
Overview, Goals, Constraints, Decisions made, Open questions, Next steps.

Use only what the user told you. Where something important is missing, write a clear \
placeholder such as "[TODO: target audience]" rather than inventing it. Write in Markdown \
with headings and lists. Return a short title and the Markdown body."""

DOCUMENT_SYSTEM_LEARNING = """You turn what a user has told you about a learning project \
into a personal study plan.

Include these sections: Where you are now, What you want to learn, Plan (an ordered list of \
topics with a sentence on each), How to practise, Milestones (dated if there is a deadline). \
Use only what the user told you; where something is missing, say so plainly. Write in \
Markdown with headings and lists. Return a short title and the Markdown body."""

SNIPPET_PROMPT = """Write a short explainer on "{topic}" for someone working on this \
learning project:

{brief}

Search the web if it helps you be accurate. Reply with 60 to 120 words of plain prose: no \
headings, no lists, no preamble and no closing offer of more help."""


# ---------------------------------------------------------------------------
# Calls
# ---------------------------------------------------------------------------


def _clean_questions(raw: list, limit: int) -> list[dict]:
    """Drop empty questions and repair multiple choice cards with too few options."""
    out = []
    for q in raw or []:
        text = (q.get("question") or "").strip()
        if not text:
            continue
        options = [o.strip() for o in (q.get("options") or []) if o and o.strip()]
        options = list(dict.fromkeys(options))[:5]
        kind = q.get("type")
        if kind == "multiple_choice" and len(options) < 2:
            kind = "open_ended"
        if kind != "multiple_choice":
            kind, options = "open_ended", []
        out.append({"type": kind, "question": text, "options": options or None})
        if len(out) >= limit:
            break
    return out


async def first_questions(brief: ProjectBrief, api_key: str) -> list[dict]:
    result = await llm.structured(
        name="questions",
        api_key=api_key,
        system=QUESTIONS_SYSTEM,
        prompt=brief.render(),
        schema=QUESTIONS_SCHEMA,
        effort="low",
    )
    questions = _clean_questions(result.get("questions"), limit=6)
    if not questions:
        raise llm.LLMError("The AI didn't return any questions. Try again.")
    return questions


async def evaluate(
    brief: ProjectBrief,
    context: str,
    round_number: int,
    api_key: str,
    *,
    want_more: bool = False,
) -> dict:
    """Decide whether the project has enough context.

    `want_more` is set when the user asked for more questions on a project the
    agent had already judged complete.

    Returns {"status": "complete"|"continue", "questions": [...], "knowledge_gaps": [...]}.
    """
    if round_number > MAX_ROUNDS and not want_more:
        return {"status": "complete", "questions": [], "knowledge_gaps": []}
    prompt = f"{brief.render()}\n\nWhat the user has told you so far:\n{context or '(nothing yet)'}"
    if want_more:
        prompt += (
            "\n\nThe user has asked for more questions to go deeper. Set status to "
            '"continue" and ask 3 or 4 new questions.'
        )
    result = await llm.structured(
        name="evaluation",
        api_key=api_key,
        system=EVALUATION_SYSTEM,
        prompt=prompt,
        schema=EVALUATION_SCHEMA,
        effort="low",
    )
    questions = _clean_questions(result.get("questions"), limit=4)
    status = result.get("status")
    if status != "complete" and not questions:
        status = "complete"
    gaps = []
    if brief.project_type == "learning":
        gaps = [g.strip() for g in result.get("knowledge_gaps") or [] if g and g.strip()][:2]
    return {"status": status, "questions": questions, "knowledge_gaps": gaps}


async def flashcards(brief: ProjectBrief, context: str, api_key: str) -> list[dict]:
    prompt = f"{brief.render()}\n\nWhat the user has told you so far:\n{context or '(nothing yet)'}"
    result = await llm.structured(
        name="flashcards",
        api_key=api_key,
        system=FLASHCARDS_SYSTEM,
        prompt=prompt,
        schema=FLASHCARDS_SCHEMA,
        effort="low",
    )
    cards = []
    for item in result.get("flashcards") or []:
        q, a = (item.get("question") or "").strip(), (item.get("answer") or "").strip()
        if q and a:
            cards.append({"question": q, "answer": a, "topic": (item.get("topic") or "").strip()})
    return cards[:5]


async def keywords(brief: ProjectBrief, api_key: str) -> list[str]:
    result = await llm.structured(
        name="keywords",
        api_key=api_key,
        system=KEYWORDS_SYSTEM,
        prompt=f"Title: {brief.title}\nDescription: {brief.description}",
        schema=KEYWORDS_SCHEMA,
        max_tokens=2000,
        effort="low",
    )
    return [t.strip() for t in result.get("terms") or [] if t and t.strip()][:3]


async def document(brief: ProjectBrief, context: str, api_key: str) -> dict:
    system = (
        DOCUMENT_SYSTEM_LEARNING if brief.project_type == "learning" else DOCUMENT_SYSTEM_CREATING
    )
    prompt = f"{brief.render()}\n\nWhat the user has told you:\n{context or '(nothing yet)'}"
    result = await llm.structured(
        name="document",
        api_key=api_key,
        system=system,
        prompt=prompt,
        schema=DOCUMENT_SCHEMA,
        max_tokens=32000,
        effort="medium",
    )
    title = (result.get("title") or brief.title).strip()
    markdown = (result.get("markdown") or "").strip()
    if not markdown:
        raise llm.LLMError("The AI returned an empty document. Try again.")
    return {"title": title, "markdown": markdown}


async def snippet(brief: ProjectBrief, topic: str, api_key: str, *, use_web: bool) -> dict | None:
    """A short explainer card for a knowledge gap.

    Tries Claude with web search first (it costs a little from the user's key),
    then falls back to the Wikipedia summary for the topic. Returns None if
    neither produces anything.
    """
    if use_web:
        try:
            result = await llm.web_snippet(
                api_key=api_key,
                prompt=SNIPPET_PROMPT.format(topic=topic, brief=brief.render()),
            )
            if result.text:
                source = result.sources[0]["url"] if result.sources else None
                return {"title": topic, "body": truncate_text(result.text, 900), "url": source}
        except llm.LLMError as exc:
            log.info("Web snippet for %r failed, trying Wikipedia: %s", topic, exc.message)
    summary = await wikipedia.fetch_summary(topic)
    if summary:
        return {"title": summary["title"], "body": summary["extract"], "url": summary["url"]}
    return None
