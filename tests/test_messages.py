"""The daily message: parsing, the dataset's copy over the default, the daily rotation."""

from datetime import date
from pathlib import Path

import pytest

from jikido import messages, pagefile
from jikido.messages import DEFAULTS_DIR, Message, parse, source, today

TEXT = """\
First line
second line

— Someone, Somewhere
---

---

No attribution.
---
— only an attribution
"""


def test_parse() -> None:
    assert parse(TEXT) == [
        Message("First line\nsecond line", "Someone, Somewhere"),
        Message("No attribution.", None),
    ]


def test_defaults_parse() -> None:
    shipped = parse((DEFAULTS_DIR / "messages.txt").read_text(encoding="utf-8"))
    assert len(shipped) > 100
    assert all(m.text for m in shipped)


def test_source_prefers_the_dataset(tmp_path: Path) -> None:
    assert source(tmp_path) == DEFAULTS_DIR / "messages.txt"
    (tmp_path / "messages.txt").write_text("mine\n")
    assert source(tmp_path) == tmp_path / "messages.txt"


def test_today_cycles_by_day(tmp_path: Path) -> None:
    (tmp_path / "messages.txt").write_text("a\n---\nb\n---\nc\n")
    day = date(2026, 10, 25)
    picks = [today(tmp_path, date.fromordinal(day.toordinal() + n)) for n in range(4)]
    assert picks[0] == picks[3]
    assert len({m.text for m in picks if m}) == 3


def test_today_none_when_empty_or_unreadable(tmp_path: Path) -> None:
    (tmp_path / "messages.txt").write_text("---\n")
    assert today(tmp_path, date(2026, 10, 25)) is None
    (tmp_path / "messages.txt").write_bytes(b"\xff\xfe")
    assert today(tmp_path, date(2026, 10, 25)) is None


def test_write_needs_the_version_and_keeps_mode(tmp_path: Path) -> None:
    sent = pagefile.version(messages.text(tmp_path))  # the default set, before any copy
    messages.write(tmp_path, sent, "One\n---\nTwo  \n— Someone\n\n")
    own = tmp_path / "messages.txt"
    assert own.read_text() == "One\n---\nTwo\n— Someone\n"
    own.chmod(0o600)
    messages.write(tmp_path, pagefile.version(own.read_text()), "Three")
    assert own.read_text() == "Three\n" and own.stat().st_mode & 0o777 == 0o600
    with pytest.raises(pagefile.StaleError):
        messages.write(tmp_path, sent, "Four")
    with pytest.raises(pagefile.EditError, match="at most"):
        messages.write(tmp_path, pagefile.version("Three\n"), "x" * (messages.MAX_BYTES + 1))


def test_text_of_an_unreadable_file(tmp_path: Path) -> None:
    (tmp_path / "messages.txt").write_bytes(b"\xff\xfe")
    assert messages.text(tmp_path) == ""
