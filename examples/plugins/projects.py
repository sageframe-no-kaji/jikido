#!/usr/bin/env python3
"""An example panel plugin: a status file of projects becomes the panel `projects`.

It follows the producer's rules in docs/panels.md. Each project is one line keyed by its id: what
is next, then what happened last, each in one sentence of plain text, cut at 2,000 characters on
a word. A blocked project leads with its hold in the strong tone; open to-dos stay off the line.
A project with nothing next says `no next step set`, and one out of date gets the quiet tone and
an `as of` note. The most recently updated project comes first. Standard library only.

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
SENTENCE = re.compile(r".+?[.!?…](?=\s|$)")


def plain(text: str | None) -> str:
    """The first paragraph, without markdown marks, on one line."""
    paragraphs = [part for part in re.split(r"\n\s*\n", text or "") if part.strip()]
    first = paragraphs[0] if paragraphs else ""
    return " ".join(MARKS.sub("", LEADS.sub("", first)).split())


def sentence(text: str | None) -> str:
    """The first sentence of the first paragraph, ended with a full stop."""
    words = plain(text)
    found = SENTENCE.match(words)
    first = found.group(0) if found else words
    return first if not first or first[-1] in ".!?…" else first + "."


def cut(text: str, limit: int = LIMIT) -> str:
    """At most limit characters, cut at the last word before it and ended with an ellipsis."""
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = head.rfind(" ")
    return (head[:space] if space > 0 else head).rstrip() + "…"


def short_date(value: str) -> str:
    """`2026-10-12` as `12 Oct`."""
    day = date.fromisoformat(value[:10])
    return f"{day.day} {day:%b}"


def held(holdup: str | None) -> str:
    """The hold's first sentence, led by `Blocked`: `BLOCKED: x` reads `Blocked: x`."""
    reason = sentence(holdup)
    if reason.startswith("BLOCKED"):
        return "Blocked" + reason.removeprefix("BLOCKED")
    return f"Blocked: {reason or 'no reason given.'}"


def line(project: dict[str, Any]) -> dict[str, str]:
    """One project as one panel line."""
    step = sentence(project.get("next"))
    unset = not step or step.lower().startswith("unset")
    parts = ["no next step set." if unset else f"Next: {step}"]
    if project.get("blocked"):
        parts.insert(0, held(project.get("holdup")))
    if last := sentence(project.get("last")):
        parts.append(f"Last: {last}")
    text = " ".join(parts)
    if unset and len(parts) == 1:
        text = text.rstrip(".")
    notes = [project["stage"]] if project.get("stage") else []
    if project.get("updated"):
        notes.append(f"updated {short_date(project['updated'])}")
    if project.get("stale") and project.get("as_of"):
        notes.append(f"as of {short_date(project['as_of'])}")
    found = {"key": project["id"], "label": project.get("name") or project["id"], "text": cut(text)}
    if notes:
        found["note"] = " · ".join(notes)
    if project.get("blocked"):
        found["tone"] = "strong"
    elif unset or project.get("stale"):
        found["tone"] = "quiet"
    return found


def panel(status: dict[str, Any]) -> dict[str, Any]:
    """The push document for the whole status file, the most recently updated project first."""
    ordered = sorted(status["projects"], key=lambda project: project.get("updated") or "")
    return {
        "panel": "projects",
        "title": "Projects",
        "expected_every": 3600,
        "lines": [line(project) for project in reversed(ordered)],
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
