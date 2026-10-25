"""The daily message: parsing, the dataset's copy over the default, the daily rotation."""

from datetime import date
from pathlib import Path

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
