"""`tasks.md`: the lists. Plain GitHub checklist markdown in the dataset, one list per `##`.

Every line is kept, whatever it is, so an unchanged file writes back byte for byte and a write
changes only the lines it means to. An item is a top-level `- [ ]` or `- [x]` line under a
heading; an indented line directly below it belongs to it. An indented checklist line among
those is a sub-item, and a line indented deeper than a sub-item belongs to the sub-item: two
levels, no more. An item ending in `#daily` repeats. Everything else (prose, other bullets,
blank lines, anything before the first `##`) is kept as written and never shown.

The daily reset unticks ticked `#daily` items and removes the other ticked items with their
indented lines; a ticked sub-item under an unticked item goes alone. The last reset is recorded
in `lists-reset.json`, so `tasks.md` stays clean, and a reset missed while the service was down
runs once when it starts.

The page changes the file one item at a time: add, tick, edit, delete, move, and indent or
outdent to change an item's level. Each is a function from the parsed file to the new text that
touches only that item's lines. An item is addressed by its list's key, its position among the
list's items and, for a sub-item, its position among its item's sub-items, ticked items counted.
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
FORMAT = """\
<!--
Jikidō lists. Each "##" heading starts a list, shown as a widget.
  - [ ] an item        - [x] ticked: hidden now, removed at 04:00
  - [ ] stretch #daily  repeats: unticked at 04:00 instead
    - [ ] a sub-item: a checklist line indented under an item
Any other indented line under an item is a note: kept, not shown.
Anything else, like this comment, is kept and never shown.
Format: docs/lists.md
-->
"""
STARTER = FORMAT + "\n## Today\n"
MAX_BYTES = 1024 * 1024
CHECK_SECONDS = 60

HEADING = re.compile(r"^##(?:[ \t]+(.*))?$")
ITEM = re.compile(r"^- \[([ xX])\](?:[ \t]+(.*))?$")
SUB = re.compile(r"^([ \t]+)- \[([ xX])\](?:[ \t]+(.*))?$")
MARK = re.compile(r"^([ \t]*- \[)([ xX])(\])")
DAILY = re.compile(r"(?:^|[ \t])#daily[ \t]*$")
TAB = 4  # a tab indents as far as four spaces
SUB_LEAD = "  "  # a new sub-item: the item's indentation (none) plus two spaces


@dataclass
class Item:
    """One checklist item: its line, its indented lines (a sub-item's among them), the text
    the page shows, and the text as written, `#daily` included."""

    line: int
    ticked: bool
    text: str
    daily: bool
    extra: list[int] = field(default_factory=list)
    raw: str = ""
    subs: list["Item"] = field(default_factory=list)
    indent: int = 0

    @property
    def end(self) -> int:
        """The line after the item's last: an item and its indented lines are one run."""
        return (self.extra[-1] if self.extra else self.line) + 1

    @property
    def open_subs(self) -> list["Item"]:
        return [sub for sub in self.subs if not sub.ticked]


@dataclass
class TaskList:
    """One `##` section: its heading text, its widget key, its heading's line and its items in
    file order."""

    title: str
    key: str
    items: list[Item] = field(default_factory=list)
    line: int = 0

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


def body_of(line: str) -> str:
    return line.rstrip("\n").rstrip("\r")


def ending(line: str) -> str:
    return "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""


def leading(line: str) -> str:
    """The spaces and tabs a line starts with."""
    return line[: len(line) - len(line.lstrip(" \t"))]


def width(line: str) -> int:
    """How far a line is indented, a tab counting as far as four spaces."""
    return len(leading(line).expandtabs(TAB))


def make_item(line: int, mark: str, words: str | None, indent: int) -> Item:
    raw = (words or "").rstrip()
    daily = DAILY.search(raw) is not None
    text = DAILY.sub("", raw).rstrip() if daily else raw
    return Item(line, mark != " ", text, daily, raw=raw, indent=indent)


def parse(text: str) -> Tasks:
    """Every line of tasks.md, and the lists, items and sub-items among them."""
    lines = split_lines(text)
    lists: list[TaskList] = []
    taken: set[str] = set()
    last: Item | None = None
    sub: Item | None = None
    for index, line in enumerate(lines):
        body = body_of(line)
        heading = HEADING.match(body)
        if heading:
            title = (heading.group(1) or "").strip()
            lists.append(TaskList(title, key_for(title, taken), line=index))
            last = sub = None
            continue
        item = ITEM.match(body)
        if item and lists:
            last, sub = make_item(index, item.group(1), item.group(2), 0), None
            lists[-1].items.append(last)
            continue
        if last is not None and body[:1] in (" ", "\t") and body.strip():
            last.extra.append(index)
            deep = width(body)
            if sub is not None and deep > sub.indent:
                sub.extra.append(index)  # a note of the sub-item, or a third level: a note
                continue
            found = SUB.match(body)
            sub = make_item(index, found.group(2), found.group(3), deep) if found else None
            if sub is not None:
                last.subs.append(sub)
            continue
        last = sub = None
    return Tasks(lines, lists)


def mark(line: str, done: bool) -> str:
    """The checklist line ticked or unticked; one already so is left as written."""
    found = MARK.match(line)
    if found is None or (found.group(2) != " ") == done:
        return line
    return MARK.sub(rf"\g<1>{'x' if done else ' '}\g<3>", line, count=1)


def reset(tasks: Tasks) -> str:
    """The file after the daily reset, every other line as it was:
    - a ticked `#daily` item is unticked and keeps its sub-items as they are;
    - any other ticked item goes with its indented lines, sub-items included;
    - under an unticked item, a ticked sub-item goes alone with its own notes, or is unticked
      if it is `#daily`."""
    lines = list(tasks.lines)
    gone: set[int] = set()

    def roll(item: Item, run: range) -> None:
        if item.daily:
            lines[item.line] = mark(lines[item.line], False)
        else:
            gone.update(run)

    for task_list in tasks.lists:
        for item in task_list.items:
            if item.ticked:
                roll(item, range(item.line, item.end))
                continue
            for sub in item.subs:
                if sub.ticked:
                    roll(sub, range(sub.line, sub.end))
    return "".join(line for index, line in enumerate(lines) if index not in gone)


# The page's changes, one item at a time.

Change = Callable[[Tasks], str]


def find(tasks: Tasks, key: str) -> TaskList:
    for task_list in tasks.lists:
        if task_list.key == key:
            return task_list
    raise pagefile.EditError(f"no list {key!r} in tasks.md")


def pick(items: list[Item], at: int) -> Item:
    if not 0 <= at < len(items):
        raise pagefile.EditError("no such item in the list")
    return items[at]


def locate(tasks: Tasks, key: str, pos: int, sub: int | None) -> tuple[Item, Item | None]:
    """The addressed item, and its item when it is a sub-item."""
    item = pick(find(tasks, key).items, pos)
    return (item, None) if sub is None else (pick(item.subs, sub), item)


def one_line(text: str) -> str:
    words = text.strip()
    if not words:
        raise pagefile.EditError("an item needs some text")
    if "\n" in words or "\r" in words:
        raise pagefile.EditError("an item is one line")
    return words


def retext(line: str, text: str) -> str:
    """The checklist line with new text, its indentation, box and line ending kept."""
    found = MARK.match(line)
    assert found is not None  # only ever called on an item's own line
    return f"{found.group(1)}{found.group(2)}{found.group(3)} {one_line(text)}{ending(line)}"


def rewrite(tasks: Tasks, change: Callable[[list[str]], list[str]]) -> str:
    """The file after a change to its lines. A file without a final newline is given one while
    lines move, and it is taken off again after."""
    lines = list(tasks.lines)
    missing = bool(lines) and not ending(lines[-1])
    if missing:
        lines[-1] += ending(lines[-2]) if len(lines) > 1 else "\n"
    after = change(lines)
    text = "".join(after)
    return text[: len(text) - len(ending(after[-1]))] if missing and after else text


def relocate(lines: list[str], run: range, at: int, moved: list[str]) -> list[str]:
    """The lines with run taken out and moved put in its place before line at (an index in
    the lines as they were, outside run)."""
    if at <= run.start:
        return lines[:at] + moved + lines[at : run.start] + lines[run.stop :]
    return lines[: run.start] + lines[run.stop : at] + moved + lines[at:]


def sub_lead(tasks: Tasks, parent: Item) -> str:
    """How a new sub-item of parent is indented: as its sub-items already are, or two spaces
    when it is the first."""
    return leading(tasks.lines[parent.subs[-1].line]) if parent.subs else SUB_LEAD


def add(tasks: Tasks, key: str, text: str, under: bool = False) -> str:
    """A new unticked item after the list's last item and its indented lines. Under, a new
    unticked sub-item of the last item showing, after that item's lines."""
    task_list = find(tasks, key)
    words = one_line(text)
    lead = ""
    if under:
        if not task_list.open:
            raise pagefile.EditError("there is no item showing to go under")
        parent = task_list.open[-1]
        after, lead = parent.end, sub_lead(tasks, parent)
    else:
        after = task_list.items[-1].end if task_list.items else task_list.line + 1

    def change(lines: list[str]) -> list[str]:
        near = lines[after - 1]
        return [*lines[:after], f"{lead}- [ ] {words}{ending(near)}", *lines[after:]]

    return rewrite(tasks, change)


def new_list(tasks: Tasks, title: str) -> str:
    """A new, empty list at the end of the file, after a blank line. A file with nothing in it
    gets the format comment first, as a new file from the Lists page does."""
    name = one_line(title).lstrip("#").strip()
    if not name:
        raise pagefile.EditError("a list needs a name")
    text = tasks.render()
    if not text:
        return f"{FORMAT}\n## {name}\n"
    last = tasks.lines[-1]
    end = next((ending(line) for line in reversed(tasks.lines) if ending(line)), "\n")
    if not ending(last):
        text += end
    if body_of(last).strip():
        text += end
    return f"{text}## {name}{end}"


def tick(tasks: Tasks, key: str, pos: int, sub: int | None, done: bool) -> str:
    """Tick or untick one item; only its box changes."""
    item, _ = locate(tasks, key, pos, sub)

    def change(lines: list[str]) -> list[str]:
        lines[item.line] = mark(lines[item.line], done)
        return lines

    return rewrite(tasks, change)


def edit(tasks: Tasks, key: str, pos: int, sub: int | None, text: str) -> str:
    """Replace one item's text with the text as typed, `#daily` and all."""
    item, _ = locate(tasks, key, pos, sub)

    def change(lines: list[str]) -> list[str]:
        lines[item.line] = retext(lines[item.line], text)
        return lines

    return rewrite(tasks, change)


def delete(tasks: Tasks, key: str, pos: int, sub: int | None) -> str:
    """Remove one item with its indented lines; an item's sub-items go with it."""
    item, _ = locate(tasks, key, pos, sub)
    return rewrite(tasks, lambda lines: lines[: item.line] + lines[item.end :])


def move(tasks: Tasks, key: str, pos: int, sub: int | None, to: int) -> str:
    """Move one item with its indented lines so it is at position to among its siblings: an
    item among the list's items, a sub-item among its item's sub-items."""
    item, parent = locate(tasks, key, pos, sub)
    siblings = parent.subs if parent is not None else find(tasks, key).items
    target = pick(siblings, to)
    if target is item:
        return tasks.render()
    at = target.line if target.line < item.line else target.end
    run = range(item.line, item.end)
    return rewrite(tasks, lambda lines: relocate(lines, run, at, lines[run.start : run.stop]))


def under(tasks: Tasks, key: str, pos: int) -> int:
    """The position of the item a Tab at pos goes under: the nearest unticked item above."""
    task_list = find(tasks, key)
    item = pick(task_list.items, pos)
    if item.subs:
        raise pagefile.EditError("an item with sub-items stays at the top level")
    for above in range(pos - 1, -1, -1):
        if not task_list.items[above].ticked:
            return above
    raise pagefile.EditError("there is no item above to go under")


def indent(tasks: Tasks, key: str, pos: int, text: str | None = None) -> str:
    """Make an item the last sub-item of the nearest unticked item above it, moved to the end
    of that item's lines; its notes go as much deeper with it. The new sub-item takes its
    siblings' indentation, or two spaces when it is the first. With text, the item's text
    changes in the same write."""
    task_list = find(tasks, key)
    parent = task_list.items[under(tasks, key, pos)]
    item = task_list.items[pos]
    lead = sub_lead(tasks, parent)

    def change(lines: list[str]) -> list[str]:
        own = lines[item.line] if text is None else retext(lines[item.line], text)
        moved = [lead + line for line in [own, *(lines[n] for n in item.extra)]]
        return relocate(lines, range(item.line, item.end), parent.end, moved)

    return rewrite(tasks, change)


def outdent(tasks: Tasks, key: str, pos: int, sub: int, text: str | None = None) -> str:
    """Make a sub-item a top-level item, placed after its old item and that item's remaining
    sub-items; its notes come out as far as it does. With text, its text changes too."""
    item, parent = locate(tasks, key, pos, sub)
    assert parent is not None  # a sub index always yields the sub-item's item

    def change(lines: list[str]) -> list[str]:
        own = lines[item.line] if text is None else retext(lines[item.line], text)
        notes = [" " * (width(lines[n]) - item.indent) + lines[n].lstrip(" \t") for n in item.extra]
        moved = [own.lstrip(" \t"), *notes]
        return relocate(lines, range(item.line, item.end), parent.end, moved)

    return rewrite(tasks, change)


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
STALE_ITEM = "tasks.md changed since the page read it; nothing was changed. Here it is now."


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
        parsed, notices, _ = self.snapshot()
        return parsed, notices

    def snapshot(self) -> tuple[Tasks | None, list[str], str]:
        """As load, with the fingerprint of the bytes read, which a page's change sends back."""
        try:
            data = self.read()
        except OSError as exc:
            return None, [cannot_read(exc)], ""
        if data is None:
            return None, [], fingerprint(b"")
        try:
            return parse(data.decode("utf-8")), [], fingerprint(data)
        except UnicodeDecodeError:
            return None, [NOT_UTF8], fingerprint(data)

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

    def change(self, sent: str, change: Change, create: bool = False) -> None:
        """Apply one change from the page, if the file is still the one the page read. With
        create, a missing file counts as an empty one and is written."""
        with self.lock:
            try:
                data = self.read()
            except OSError as exc:
                raise pagefile.EditError(cannot_read(exc)) from exc
            if fingerprint(data or b"") != sent:
                raise pagefile.StaleError
            if data is None and not create:
                raise pagefile.EditError("there is no tasks.md yet")
            data = data or b""
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise pagefile.EditError(NOT_UTF8) from exc
            after = change(parse(text)).encode()
            if len(after) > MAX_BYTES:
                raise pagefile.EditError(f"tasks.md is at most {MAX_BYTES // 1024} KB")
            if after != data:
                self._write(after)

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
