"""The message: one entry from `messages.txt`, changing every so many minutes (once a day by
default), on the clock in the page's time zone.

Entries are separated by a line of `---`. A last line beginning `— ` is the attribution.
The dataset's copy replaces the shipped default; edit mode writes that copy.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jikido import pagefile
from jikido.storage import write_atomic

DEFAULTS_DIR = Path(__file__).resolve().parents[2] / "defaults"
ATTRIBUTION = "— "
MAX_BYTES = 200 * 1024


@dataclass(frozen=True)
class Message:
    text: str
    attribution: str | None


def parse(text: str) -> list[Message]:
    """Every non-empty entry in a messages file."""
    entries: list[list[str]] = [[]]
    for line in text.splitlines():
        if line.strip() == "---":
            entries.append([])
        else:
            entries[-1].append(line.rstrip())
    messages: list[Message] = []
    for lines in entries:
        while lines and not lines[-1]:
            lines.pop()
        while lines and not lines[0]:
            lines.pop(0)
        if not lines:
            continue
        attribution = None
        if lines[-1].startswith(ATTRIBUTION):
            attribution = lines.pop().removeprefix(ATTRIBUTION).strip()
            while lines and not lines[-1]:
                lines.pop()
        if lines:
            messages.append(Message(text="\n".join(lines), attribution=attribution))
    return messages


def source(data_dir: Path) -> Path:
    """The dataset's messages.txt if there is one, else the default set."""
    own = data_dir / "messages.txt"
    return own if own.is_file() else DEFAULTS_DIR / "messages.txt"


@dataclass(frozen=True)
class Shown:
    """The entry the header shows, the slot it is shown in, and how many entries there are."""

    message: Message
    slot: int
    count: int


def slot(now: datetime, every: int) -> int:
    """The `every`-minute slot that `now` falls in, counted from midnight of day one in the
    clock's own zone."""
    return (now.toordinal() * 1440 + now.hour * 60 + now.minute) // every


def current(
    data_dir: Path, now: datetime, every: int, skip: int = 0, taken_in: str | None = None
) -> Shown | None:
    """The entry for the slot `now` falls in, modulo the count, so the file's order cycles.

    A browser that has stepped on sends `skip`, the steps it took, and `taken_in`, the slot it
    took them in. They count only in that slot: once the slot changes, every browser is back
    on the scheduled entry. With no `taken_in`, `skip` counts as sent.
    """
    try:
        messages = parse(source(data_dir).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None
    if not messages:
        return None
    number = slot(now, every)
    if taken_in is not None and taken_in != str(number):
        skip = 0
    return Shown(messages[(number + skip) % len(messages)], number, len(messages))


def text(data_dir: Path) -> str:
    """The messages file as it is now: the dataset's, else the default set."""
    try:
        return source(data_dir).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def write(data_dir: Path, sent: str, new: str) -> None:
    """Save the dataset's messages.txt if the text is still the version the page read."""
    if pagefile.version(text(data_dir)) != sent:
        raise pagefile.StaleError
    if len(new.encode()) > MAX_BYTES:
        raise pagefile.EditError(f"messages.txt is at most {MAX_BYTES // 1024} KB")
    path = data_dir / "messages.txt"
    mode = path.stat().st_mode & 0o777 if path.is_file() else 0o644
    body = "\n".join(line.rstrip() for line in new.replace("\r\n", "\n").splitlines())
    write_atomic(path, (body.strip("\n") + "\n").encode())
    path.chmod(mode)
