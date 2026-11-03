"""Dismissed yellow lines: an X on a warning hides it until midnight in the page's time zone.

A dismissal names a subject and a problem, so the same subject raising a different problem shows
at once. Red is never dismissed. Dismissals live in `dismissed-yellow.json` in the dataset,
written whole, with expired entries dropped on each write; a file that cannot be read counts as
no dismissals, so the worst it can do is show a line again.
"""

import json
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from jikido.storage import write_atomic

FILE = "dismissed-yellow.json"
MAX_FIELD = 2048


def until_midnight(now: datetime, zone: ZoneInfo) -> datetime:
    """The next midnight in zone after now."""
    tomorrow = now.astimezone(zone).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time(), tzinfo=zone)


def _entries(data_dir: Path, now: datetime) -> list[dict[str, str]]:
    """The stored dismissals that have not expired."""
    try:
        raw = json.loads((data_dir / FILE).read_text(encoding="utf-8"))
        rows = raw["dismissed"]
        return [
            {"subject": str(row["subject"]), "problem": str(row["problem"]), "until": row["until"]}
            for row in rows
            if datetime.fromisoformat(row["until"]) > now
        ]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def active(data_dir: Path, now: datetime) -> set[tuple[str, str]]:
    """Every (subject, problem) dismissed and not yet expired."""
    return {(row["subject"], row["problem"]) for row in _entries(data_dir, now)}


def dismiss(data_dir: Path, subject: str, problem: str, now: datetime, zone: ZoneInfo) -> None:
    """Hide subject's warning about problem until the next midnight in zone."""
    if not subject or len(subject) > MAX_FIELD or len(problem) > MAX_FIELD:
        raise ValueError("a dismissal names a subject and a problem")
    rows = [
        row
        for row in _entries(data_dir, now)
        if (row["subject"], row["problem"]) != (subject, problem)
    ]
    rows.append(
        {"subject": subject, "problem": problem, "until": until_midnight(now, zone).isoformat()}
    )
    write_atomic(data_dir / FILE, json.dumps({"dismissed": rows}, indent=2).encode())
