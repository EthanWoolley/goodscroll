"""Privacy policy and terms, served as plain HTML pages.

App store listings need a public privacy policy URL; this gives one at
<api>/privacy without separate hosting. The text lives in backend/legal/.
"""

import html
import re
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from backend.config import get_settings

router = APIRouter(tags=["legal"])

LEGAL_DIR = Path(__file__).resolve().parent.parent / "legal"
UPDATED = "2 December 2026"

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{font:16px/1.6 -apple-system,system-ui,sans-serif;max-width:680px;margin:0 auto;
padding:32px 16px;color:#1a1a1a;background:#fff}}
h1{{font-size:28px}} h2{{font-size:20px;margin-top:32px}}
@media (prefers-color-scheme: dark){{body{{color:#eee;background:#0a0a0a}} a{{color:#9cf}}}}
</style></head><body>{body}</body></html>"""


def _inline(text: str) -> str:
    text = html.escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)


def render_markdown(md: str) -> str:
    """Just enough Markdown for these pages: headings, paragraphs, lists, bold."""
    out: list[str] = []
    for block in md.strip().split("\n\n"):
        lines = block.strip().splitlines()
        if all(line.startswith("- ") for line in lines):
            out.append("<ul>" + "".join(f"<li>{_inline(li[2:])}</li>" for li in lines) + "</ul>")
            continue
        line = " ".join(lines)
        level = len(line) - len(line.lstrip("#"))
        if 0 < level <= 3 and line[level:level + 1] == " ":
            out.append(f"<h{level}>{_inline(line[level + 1:])}</h{level}>")
        else:
            out.append(f"<p>{_inline(line)}</p>")
    return "\n".join(out)


@lru_cache
def _page(name: str) -> str:
    md = (LEGAL_DIR / f"{name}.md").read_text()
    md = md.replace("{{CONTACT_EMAIL}}", get_settings().contact_email).replace(
        "{{UPDATED}}", UPDATED
    )
    title = md.splitlines()[0].lstrip("# ").strip()
    return PAGE.format(title=html.escape(title), body=render_markdown(md))


@router.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
async def privacy():
    return _page("privacy")


@router.get("/terms", response_class=HTMLResponse, include_in_schema=False)
async def terms():
    return _page("terms")
