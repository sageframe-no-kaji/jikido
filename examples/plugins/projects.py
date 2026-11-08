#!/usr/bin/env python3
"""An example panel plugin: a status file of projects becomes the panel `projects`.

It follows the producer's rules in docs/panels.md: plain text, cut at 2,000 characters on a
word, one line per project keyed by its id, `no next step set` and the quiet tone for a project
with none, the quiet tone and an `as of` note for one out of date, and what holds it up after
the text. Standard library only.

    python3 projects.py status.json --dry-run     # print the panel
    JIKIDO_URL=https://start.example.com JIKIDO_PUSH_TOKEN=... python3 projects.py status.json
"""

import json
import os
import re
import sys
import urllib.request
from datetime import date
from typing import Any

LIMIT = 2000
LEADS = re.compile(r"^\s*(?:[-*+]|#+)\s+", re.MULTILINE)
MARKS = re.compile(r"\*\*|__|`")


def plain(text: str | None) -> str:
    """The first paragraph, without markdown marks, on one line."""
    paragraphs = [part for part in re.split(r"\n\s*\n", text or "") if part.strip()]
    first = paragraphs[0] if paragraphs else ""
    return " ".join(MARKS.sub("", LEADS.sub("", first)).split())


def cut(text: str, limit: int = LIMIT) -> str:
    """At most limit characters, cut at the last word before it and ended with an ellipsis."""
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = head.rfind(" ")
    return (head[:space] if space > 0 else head).rstrip() + "…"


def as_of(value: str) -> str:
    """`2026-10-12` as `as of 12 Oct`."""
    day = date.fromisoformat(value[:10])
    return f"as of {day.day} {day:%b}"


def line(project: dict[str, Any]) -> dict[str, str]:
    """One project as one panel line."""
    step = plain(project.get("next"))
    unset = not step or step.lower().startswith("unset")
    text = "no next step set" if unset else step
    held = plain(project.get("holdup"))
    if held:
        text = f"{text if text[-1] in '.!?…' else text + '.'} Held: {held}"
    notes = [project["stage"]] if project.get("stage") else []
    if project.get("stale") and project.get("as_of"):
        notes.append(as_of(project["as_of"]))
    found = {"key": project["id"], "label": project.get("name") or project["id"], "text": cut(text)}
    if notes:
        found["note"] = " · ".join(notes)
    if unset or project.get("stale"):
        found["tone"] = "quiet"
    return found


def panel(status: dict[str, Any]) -> dict[str, Any]:
    """The push document for the whole status file."""
    return {
        "panel": "projects",
        "title": "Projects",
        "expected_every": 3600,
        "lines": [line(project) for project in status["projects"]],
    }


def push(document: dict[str, Any], url: str, token: str) -> str:
    """Post the panel; Jikidō's answer, or an HTTPError naming what it refused."""
    request = urllib.request.Request(
        f"{url.rstrip('/')}/push/panel/{document['panel']}",
        data=json.dumps(document).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return str(response.read().decode())


def main(argv: list[str]) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as handle:
        document = panel(json.load(handle))
    if "--dry-run" in argv:
        print(json.dumps(document, indent=2, ensure_ascii=False))
        return 0
    print(push(document, os.environ["JIKIDO_URL"], os.environ["JIKIDO_PUSH_TOKEN"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
