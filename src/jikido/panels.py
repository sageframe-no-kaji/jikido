"""Pushed panels: a title and lines that a plugin on any machine sends, and the page's own list
of lines hidden from them.

A panel says something to read; a report says how something is. A panel line never colours an
item or enters act-now or Maintenance. The panel's own silence does, when it declares how often
it pushes. The contract is `docs/panels.md`.
"""

import contextlib
import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from jikido.reports import NAME, web_link
from jikido.storage import write_atomic
from jikido.watch import Finding

KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
MAX_PANEL_BYTES = 1024 * 1024
MAX_HIDDEN = 1000
HIDDEN_FILE = "panels-hidden.json"
Tone = Literal["plain", "quiet", "strong"]


def one_line(value: str | None) -> str | None:
    """Every run of whitespace, newlines included, as one space."""
    return None if value is None else " ".join(value.split())


class Line(BaseModel):
    """One line: its key for hiding, an optional label, the text, an optional note, link and
    tone."""

    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=KEY.pattern)
    label: str | None = Field(default=None, min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2000)
    note: str | None = Field(default=None, min_length=1, max_length=200)
    link: str | None = Field(default=None, max_length=2048)
    tone: Tone = "plain"

    @field_validator("label", "text", "note", mode="before")
    @classmethod
    def flattened(cls, value: object) -> object:
        return one_line(value) if isinstance(value, str) else value

    @field_validator("link")
    @classmethod
    def web(cls, value: str | None) -> str | None:
        return web_link(value)

    @property
    def fingerprint(self) -> str:
        """What a hide is for: this line exactly as sent. Any change shows the line again."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]


class Panel(BaseModel):
    """The push document."""

    model_config = ConfigDict(extra="forbid")
    panel: str = Field(pattern=NAME.pattern)
    title: str = Field(min_length=1, max_length=200)
    link: str | None = Field(default=None, max_length=2048)
    expected_every: int | None = Field(default=None, strict=True, ge=1, le=31 * 24 * 60 * 60)
    lines: list[Line] = Field(max_length=500)

    @field_validator("title", mode="before")
    @classmethod
    def flattened(cls, value: object) -> object:
        return one_line(value) if isinstance(value, str) else value

    @field_validator("link")
    @classmethod
    def web(cls, value: str | None) -> str | None:
        return web_link(value)

    @model_validator(mode="after")
    def once_each(self) -> "Panel":
        keys = [line.key for line in self.lines]
        if len(set(keys)) != len(keys):
            raise ValueError("a key may appear only once in a panel")
        return self


class Saved(BaseModel):
    """The last good panel and when Jikidō received it."""

    model_config = ConfigDict(extra="forbid")
    panel: Panel
    received: AwareDatetime

    def findings(self, now: datetime) -> dict[str, Finding]:
        """A yellow line when a panel that declares its interval has missed it twice."""
        every = self.panel.expected_every
        if every is None or now - self.received <= timedelta(seconds=2 * every):
            return {}
        return {
            f"panel:{self.panel.panel}": Finding(
                "warn", "no push received", self.received, "check the plugin and its schedule"
            )
        }


class PanelStore:
    """Each panel replaces one file atomically; invalid pushes never reach this writer."""

    def __init__(self, data_dir: Path) -> None:
        self.directory = data_dir / "panels"

    def read(self, name: str) -> Saved:
        if not NAME.fullmatch(name):
            raise ValueError("invalid panel name")
        saved = Saved.model_validate_json((self.directory / f"{name}.json").read_bytes())
        if saved.panel.panel != name:
            raise ValueError("stored panel does not match its filename")
        return saved

    def save(self, panel: Panel, received: datetime) -> Saved:
        saved = Saved(panel=panel, received=received)
        write_atomic(self.directory / f"{panel.panel}.json", saved.model_dump_json().encode())
        return saved

    def load(self) -> tuple[list[Saved], list[str]]:
        panels: list[Saved] = []
        notices: list[str] = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                panels.append(self.read(path.stem))
            except (OSError, ValueError):
                notices.append(f"panels/{path.name}: cannot read a valid panel; push it again")
        return panels, notices


class StaleLineError(ValueError):
    """The line to hide is not the one the panel holds now."""


def _rows(data_dir: Path) -> dict[str, list[dict[str, str]]]:
    raw = json.loads((data_dir / HIDDEN_FILE).read_text(encoding="utf-8"))
    return {
        str(name): [{"key": str(row["key"]), "line": str(row["line"])} for row in rows]
        for name, rows in raw["hidden"].items()
    }


def hidden(data_dir: Path) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Each panel's hidden lines, key → fingerprint, and a notice if the file cannot be read.
    With no file, nothing is hidden."""
    try:
        rows = _rows(data_dir)
    except FileNotFoundError:
        return {}, []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}, [f"{HIDDEN_FILE}: cannot read it; every panel line shows"]
    return {name: {row["key"]: row["line"] for row in found} for name, found in rows.items()}, []


def split(saved: Saved, hides: dict[str, str]) -> tuple[list[Line], list[Line]]:
    """The panel's lines to show, and those hidden: a hide holds only while the line is
    exactly as it was when hidden."""
    shown: list[Line] = []
    kept: list[Line] = []
    for line in saved.panel.lines:
        (kept if hides.get(line.key) == line.fingerprint else shown).append(line)
    return shown, kept


def _write(data_dir: Path, name: str, rows: list[dict[str, str]]) -> None:
    every: dict[str, list[dict[str, str]]] = {}
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
        every = _rows(data_dir)
    every[name] = rows[-MAX_HIDDEN:]
    every = {panel: found for panel, found in every.items() if found}
    write_atomic(data_dir / HIDDEN_FILE, json.dumps({"hidden": every}, indent=2).encode())


def hide(data_dir: Path, saved: Saved, key: str, fingerprint: str) -> None:
    """Hide one line as it is now. A hide whose line has since changed is dropped; one whose
    key the panel no longer sends is kept, so the line stays hidden if it comes back
    unchanged."""
    current = {line.key: line.fingerprint for line in saved.panel.lines}
    if current.get(key) != fingerprint:
        raise StaleLineError("the panel changed since the page read it")
    name = saved.panel.panel
    rows = [
        row
        for row in hidden_rows(data_dir, name)
        if row["key"] != key and current.get(row["key"], row["line"]) == row["line"]
    ]
    rows.append({"key": key, "line": fingerprint})
    _write(data_dir, name, rows)


def show(data_dir: Path, name: str, key: str) -> None:
    """Show a hidden line again."""
    rows = hidden_rows(data_dir, name)
    if any(row["key"] == key for row in rows):
        _write(data_dir, name, [row for row in rows if row["key"] != key])


def hidden_rows(data_dir: Path, name: str) -> list[dict[str, str]]:
    """One panel's hidden rows, oldest first; an unreadable file counts as none."""
    try:
        return _rows(data_dir).get(name, [])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
