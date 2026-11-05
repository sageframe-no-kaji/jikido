"""`tasks.md`: the lists. Plain GitHub checklist markdown in the dataset, one list per `##`.

Every line is kept, whatever it is, so an unchanged file writes back byte for byte and a write
changes only the lines it means to. An item is a top-level `- [ ]` or `- [x]` line under a
heading; an indented line directly below it belongs to it; an item ending in `#daily` repeats.
Everything else (prose, other bullets, blank lines, anything before the first `##`) is kept as
written and never shown.

The daily reset unticks ticked `#daily` items and removes the other ticked items with their
indented lines. The last reset is recorded in `lists-reset.json`, so `tasks.md` stays clean,
and a reset missed while the service was down runs once when it starts.
"""

import asyncio
import contextlib
import hashlib
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from jikido import icons, pagefile
from jikido.storage import write_atomic

FILE = "tasks.md"
RECORD = "lists-reset.json"
# A new file opens with the format as an HTML comment: kept, never shown, hidden by renderers.
# No line in it may start with `## `, or the parser would read a list there.
STARTER = """\
<!--
Jikidō lists. Each "##" heading starts a list, shown as a widget.
  - [ ] an item        - [x] ticked: hidden now, removed at 04:00
  - [ ] stretch #daily  repeats: unticked at 04:00 instead
An indented line under an item is a note: kept, not shown.
Anything else, like this comment, is kept and never shown.
Format: docs/lists.md
-->

## Today
"""
MAX_BYTES = 1024 * 1024
CHECK_SECONDS = 60

HEADING = re.compile(r"^##(?:[ \t]+(.*))?$")
ITEM = re.compile(r"^- \[([ xX])\](?:[ \t]+(.*))?$")
TICKED = re.compile(r"^- \[[xX]\]")
DAILY = re.compile(r"(?:^|[ \t])#daily[ \t]*$")


@dataclass
class Item:
    """One checklist item: its line, its indented lines, and the text the page shows."""

    line: int
    ticked: bool
    text: str
    daily: bool
    extra: list[int] = field(default_factory=list)


@dataclass
class TaskList:
    """One `##` section: its heading text, its widget key and its items in file order."""

    title: str
    key: str
    items: list[Item] = field(default_factory=list)

    @property
    def open(self) -> list[Item]:
        """The unticked items, which are all a widget shows."""
        return [item for item in self.items if not item.ticked]


@dataclass
class Tasks:
    """The file as lines, each with its own line ending, and the lists found in them."""

    lines: list[str]
    lists: list[TaskList]

    def render(self) -> str:
        return "".join(self.lines)


def split_lines(text: str) -> list[str]:
    """The text's lines, each keeping its `\\n` (or `\\r\\n`); joined, they are the text."""
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def key_for(title: str, taken: set[str]) -> str:
    """A list's widget key: the heading in lower case, words joined by `-`, unique."""
    base = icons.words(title) or "list"
    key, n = base, 1
    while key in taken:
        n += 1
        key = f"{base}-{n}"
    taken.add(key)
    return key


def parse(text: str) -> Tasks:
    """Every line of tasks.md, and the lists and items among them."""
    lines = split_lines(text)
    lists: list[TaskList] = []
    taken: set[str] = set()
    last: Item | None = None
    for index, line in enumerate(lines):
        body = line.rstrip("\n").rstrip("\r")
        heading = HEADING.match(body)
        if heading:
            title = (heading.group(1) or "").strip()
            lists.append(TaskList(title, key_for(title, taken)))
            last = None
            continue
        item = ITEM.match(body)
        if item and lists:
            words = (item.group(2) or "").rstrip()
            daily = DAILY.search(words) is not None
            text = DAILY.sub("", words).rstrip() if daily else words
            last = Item(index, item.group(1) != " ", text, daily)
            lists[-1].items.append(last)
            continue
        if last is not None and body[:1] in (" ", "\t") and body.strip():
            last.extra.append(index)
            continue
        last = None
    return Tasks(lines, lists)


def reset(tasks: Tasks) -> str:
    """The file after the daily reset: ticked `#daily` items unticked, other ticked items gone
    with their indented lines, every other line as it was."""
    lines = list(tasks.lines)
    gone: set[int] = set()
    for task_list in tasks.lists:
        for item in task_list.items:
            if not item.ticked:
                continue
            if item.daily:
                lines[item.line] = TICKED.sub("- [ ]", lines[item.line], count=1)
            else:
                gone |= {item.line, *item.extra}
    return "".join(line for index, line in enumerate(lines) if index not in gone)


def fingerprint(data: bytes) -> str:
    """SHA-256 of the file as read; a file not yet written reads as no bytes."""
    return hashlib.sha256(data).hexdigest()


def latest_slot(now: datetime, zone: ZoneInfo, at: time) -> datetime:
    """The most recent reset time at or before now, on the clock in zone."""
    local = now.astimezone(zone)
    slot = datetime.combine(local.date(), at, tzinfo=zone)
    if slot > local:
        slot = datetime.combine(local.date() - timedelta(days=1), at, tzinfo=zone)
    return slot


def cannot_read(exc: OSError) -> str:
    return f"tasks.md: cannot read: {exc.strerror or exc}"


NOT_UTF8 = "tasks.md: not UTF-8 text; open Lists in the menu to see it"
REPLACED = "tasks.md is not UTF-8: what cannot be read shows as \ufffd, and Save keeps it so"
STALE = "tasks.md changed since this page read it; nothing was saved, and your text is below"


class ListsFile:
    """tasks.md and its reset record in one dataset. A save and a reset hold one lock, so
    neither writes over the other."""

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / FILE
        self.record = data_dir / RECORD
        self.lock = threading.Lock()

    def read(self) -> bytes | None:
        """The file's bytes, or None when there is no file; OSError when it cannot be read."""
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None

    def load(self) -> tuple[Tasks | None, list[str]]:
        """The parsed lists, and a notice when the file cannot be read (no file: no lists)."""
        try:
            data = self.read()
        except OSError as exc:
            return None, [cannot_read(exc)]
        if data is None:
            return None, []
        try:
            return parse(data.decode("utf-8")), []
        except UnicodeDecodeError:
            return None, [NOT_UTF8]

    def _write(self, data: bytes) -> None:
        mode = self.path.stat().st_mode & 0o777 if self.path.is_file() else 0o644
        write_atomic(self.path, data)
        self.path.chmod(mode)

    def save(self, sent: str, text: str) -> None:
        """Replace the file with text from the page, if it is still the file the page read."""
        body = text.replace("\r\n", "\n").encode()
        if len(body) > MAX_BYTES:
            raise pagefile.EditError(f"tasks.md is at most {MAX_BYTES // 1024} KB")
        with self.lock:
            if fingerprint(self.read() or b"") != sent:
                raise pagefile.StaleError
            self._write(body)

    def recorded(self) -> datetime | None:
        """When the last reset ran, or None when the record is missing or unreadable."""
        try:
            last = datetime.fromisoformat(json.loads(self.record.read_text("utf-8"))["last"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return last if last.tzinfo is not None else None

    def _record(self, slot: datetime) -> None:
        write_atomic(self.record, json.dumps({"last": slot.isoformat()}).encode())

    def check(self, now: datetime, zone: ZoneInfo, at: time) -> bool:
        """Run the reset once if one is owed; True when it ran. With no record, record now and
        reset nothing. A file that cannot be read is left alone and the reset stays owed."""
        slot = latest_slot(now, zone, at)
        with self.lock:
            last = self.recorded()
            if last is not None and last >= slot:
                return False
            if last is None:
                self._record(slot)
                return False
            try:
                data = self.read()
                text = None if data is None else data.decode("utf-8")
            except (OSError, UnicodeDecodeError):
                return False
            if text is not None:
                after = reset(parse(text))
                if after != text:
                    self._write(after.encode())
            self._record(slot)
            return True


class Resetter:
    """The daily reset on the page's clock: checked on start and then every minute."""

    def __init__(
        self,
        lists: ListsFile,
        when: Callable[[], tuple[ZoneInfo, time]],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.lists = lists
        self.when = when
        self.clock = clock

    def tick(self) -> bool:
        zone, at = self.when()
        return self.lists.check(self.clock(), zone, at)

    async def run(self) -> None:  # pragma: no cover - an endless loop; tick() is tested
        while True:
            await asyncio.sleep(CHECK_SECONDS)
            with contextlib.suppress(Exception):
                await asyncio.to_thread(self.tick)
