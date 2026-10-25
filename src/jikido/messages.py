"""The daily message: one entry from `messages.txt`, the same all day.

Entries are separated by a line of `---`. A last line beginning `— ` is the attribution.
The dataset's copy replaces the shipped default.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

DEFAULTS_DIR = Path(__file__).resolve().parents[2] / "defaults"
ATTRIBUTION = "— "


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


def today(data_dir: Path, day: date) -> Message | None:
    """The entry for day: day number modulo the count, so the file's order cycles."""
    try:
        messages = parse(source(data_dir).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None
    if not messages:
        return None
    return messages[day.toordinal() % len(messages)]
