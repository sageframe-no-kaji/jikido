"""Dismissed yellow lines: until midnight in the page's zone, by subject and problem."""

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from jikido import snooze

LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")


def test_until_midnight_in_the_zone() -> None:
    late = datetime(2026, 11, 3, 23, 30, tzinfo=UTC)  # 18:30 in New York
    assert snooze.until_midnight(late, LONDON) == datetime(2026, 11, 4, tzinfo=LONDON)
    assert snooze.until_midnight(late, NEW_YORK) == datetime(2026, 11, 4, tzinfo=NEW_YORK)


def test_dismiss_expires_at_midnight(tmp_path: Path) -> None:
    now = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
    assert snooze.active(tmp_path, now) == set()
    snooze.dismiss(tmp_path, "host:box", "reboot pending", now, LONDON)
    snooze.dismiss(tmp_path, "host:box", "reboot pending", now, LONDON)  # once, not twice
    assert snooze.active(tmp_path, now) == {("host:box", "reboot pending")}
    assert '"until": "2026-11-04T00:00:00+00:00"' in (tmp_path / snooze.FILE).read_text()
    tomorrow = datetime(2026, 11, 4, 0, 0, 1, tzinfo=UTC)
    assert snooze.active(tmp_path, tomorrow) == set()
    snooze.dismiss(tmp_path, "service:a", "slow", tomorrow, LONDON)
    assert "reboot pending" not in (tmp_path / snooze.FILE).read_text()  # expired, dropped


@pytest.mark.parametrize("text", ["broken", "{}", '{"dismissed": [{"subject": "x"}]}', "[]"])
def test_an_unreadable_file_counts_as_none(tmp_path: Path, text: str) -> None:
    (tmp_path / snooze.FILE).write_text(text)
    assert snooze.active(tmp_path, datetime.now(UTC)) == set()


@pytest.mark.parametrize(("subject", "problem"), [("", "x"), ("host:a", "p" * 3000)])
def test_dismiss_refuses_nonsense(tmp_path: Path, subject: str, problem: str) -> None:
    with pytest.raises(ValueError, match="names a subject"):
        snooze.dismiss(tmp_path, subject, problem, datetime.now(UTC), LONDON)
