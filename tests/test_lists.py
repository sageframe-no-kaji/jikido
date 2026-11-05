"""tasks.md: the line model, the byte-identical round trip, the fingerprint, the reset and its
catch-up."""

import hashlib
import json
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from jikido import lists, pagefile
from jikido.lists import ListsFile, Resetter, latest_slot, parse, reset

LONDON = ZoneInfo("Europe/London")
FOUR = time(4, 0)

TASKS = """\
---
title: my lists
---
Loose prose before any list.
- [ ] not in a list

## Today
- [ ] stretch #daily
- [x] call the plumber
  ask about the boiler
\tand the tap
- [X] water plants #daily
- [ ] read

## Sageframe next
Some notes about this list.
* a bullet
- [ ] write the README
- [x] done thing

  indented after a blank line
### a sub-heading
- [ ]
- [ ] #daily
- not a checkbox
"""


def test_lists_and_items() -> None:
    tasks = parse(TASKS)
    assert [(t.title, t.key) for t in tasks.lists] == [
        ("Today", "today"),
        ("Sageframe next", "sageframe-next"),
    ]
    today, nxt = tasks.lists
    assert [(i.text, i.ticked, i.daily) for i in today.items] == [
        ("stretch", False, True),
        ("call the plumber", True, False),
        ("water plants", True, True),
        ("read", False, False),
    ]
    assert [tasks.lines[n] for n in today.items[1].extra] == [
        "  ask about the boiler\n",
        "\tand the tap\n",
    ]
    assert [i.text for i in today.open] == ["stretch", "read"]
    assert [(i.text, i.daily) for i in nxt.items] == [
        ("write the README", False),
        ("done thing", False),
        ("", False),
        ("", True),
    ]
    assert nxt.items[1].extra == []  # a blank line ends an item's indented lines


def test_hash_daily_only_as_the_last_word() -> None:
    tasks = parse("## L\n- [ ] see #daily notes\n- [ ] x#daily\n- [ ] y #daily  \n")
    assert [(i.text, i.daily) for i in tasks.lists[0].items] == [
        ("see #daily notes", False),
        ("x#daily", False),
        ("y", True),
    ]


def test_headings_and_keys() -> None:
    tasks = parse("## Today\n## Today\n##\n###  Not one\n## Café & Bar!\n#Not\n")
    assert [(t.title, t.key) for t in tasks.lists] == [
        ("Today", "today"),
        ("Today", "today-2"),
        ("", "list"),
        ("Café & Bar!", "caf-bar"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        TASKS,
        "",
        "\n",
        "## Today\r\n- [ ] crlf\r\n- [x] done\r\n",
        "## Today\n- [ ] no final newline",
        "no lists at all\n\n\n",
        "## Mixed\r\n- [ ] a\n- [x] b\r\n",
    ],
)
def test_round_trip_is_byte_identical(text: str) -> None:
    assert parse(text).render() == text


def test_reset_changes_only_what_it_must() -> None:
    after = reset(parse(TASKS))
    expected = (
        TASKS.replace("- [x] call the plumber\n  ask about the boiler\n\tand the tap\n", "")
        .replace("- [X] water plants #daily", "- [ ] water plants #daily")
        .replace("- [x] done thing\n", "")
    )
    assert after == expected
    assert reset(parse(after)) == after


def test_reset_keeps_line_endings_and_a_missing_final_newline() -> None:
    assert reset(parse("## T\r\n- [x] a #daily\r\n- [x] b\r\n- [ ] c")) == (
        "## T\r\n- [ ] a #daily\r\n- [ ] c"
    )
    assert reset(parse("## T\n- [ ] a\n- [x] b")) == "## T\n- [ ] a\n"


def test_fingerprint() -> None:
    assert lists.fingerprint(b"") == hashlib.sha256(b"").hexdigest()
    assert len(lists.fingerprint(b"a")) == 64
    assert lists.fingerprint(b"a") != lists.fingerprint(b"b")


def test_latest_slot() -> None:
    before = datetime(2026, 11, 4, 3, 59, tzinfo=LONDON)
    at = datetime(2026, 11, 4, 4, 0, tzinfo=LONDON)
    assert latest_slot(before, LONDON, FOUR) == datetime(2026, 11, 3, 4, 0, tzinfo=LONDON)
    assert latest_slot(at, LONDON, FOUR) == at
    # The clock is the page's zone, whatever zone now arrives in.
    utc = datetime(2026, 7, 1, 3, 30, tzinfo=UTC)  # 04:30 in London's summer
    assert latest_slot(utc, LONDON, FOUR) == datetime(2026, 7, 1, 4, 0, tzinfo=LONDON)


@pytest.fixture
def store(tmp_path: Path) -> ListsFile:
    return ListsFile(tmp_path)


def test_load(store: ListsFile) -> None:
    assert store.load() == (None, [])
    store.path.write_text("## Today\n- [ ] a\n")
    parsed, notices = store.load()
    assert parsed is not None and parsed.lists[0].title == "Today" and notices == []
    store.path.write_bytes(b"## Caf\xe9\n")
    assert store.load() == (None, [lists.NOT_UTF8])
    store.path.unlink()
    store.path.mkdir()
    parsed, notices = store.load()
    assert parsed is None and notices[0].startswith("tasks.md: cannot read:")


def test_save(store: ListsFile) -> None:
    store.save(lists.fingerprint(b""), "## Today\r\n- [ ] a\r\n")
    assert store.path.read_bytes() == b"## Today\n- [ ] a\n"
    assert store.path.stat().st_mode & 0o777 == 0o644
    store.path.chmod(0o600)
    store.save(lists.fingerprint(store.path.read_bytes()), "## Today\n")
    assert store.path.read_text() == "## Today\n"
    assert store.path.stat().st_mode & 0o777 == 0o600


def test_save_refuses_an_unseen_change(store: ListsFile) -> None:
    store.path.write_text("## Today\n")
    seen = lists.fingerprint(store.path.read_bytes())
    store.path.write_text("## Today\n- [ ] by hand\n")
    with pytest.raises(pagefile.StaleError):
        store.save(seen, "## Today\n- [ ] from the page\n")
    assert store.path.read_text() == "## Today\n- [ ] by hand\n"


def test_save_refuses_too_much(store: ListsFile) -> None:
    with pytest.raises(pagefile.EditError, match="at most"):
        store.save(lists.fingerprint(b""), "x" * (lists.MAX_BYTES + 1))
    assert not store.path.exists()


def recorded(store: ListsFile) -> str:
    return str(json.loads(store.record.read_text())["last"])


def test_first_check_records_and_resets_nothing(store: ListsFile) -> None:
    store.path.write_text("## T\n- [x] a\n")
    now = datetime(2026, 11, 4, 12, 0, tzinfo=LONDON)
    assert store.check(now, LONDON, FOUR) is False
    assert store.path.read_text() == "## T\n- [x] a\n"
    assert recorded(store) == "2026-11-04T04:00:00+00:00"


@pytest.mark.parametrize("record", ["not json", '{"last": "2026-11-03T04:00:00"}', "{}"])
def test_an_unreadable_record_counts_as_none(store: ListsFile, record: str) -> None:
    store.record.write_text(record)
    assert store.recorded() is None


def test_down_across_the_reset_hour_resets_once(store: ListsFile) -> None:
    store.path.write_text("## T\n- [x] a #daily\n- [x] b\n- [ ] c\n")
    evening = datetime(2026, 11, 3, 22, 0, tzinfo=LONDON)
    store.check(evening, LONDON, FOUR)  # the first start: recorded, no reset
    assert store.check(evening + timedelta(hours=3), LONDON, FOUR) is False  # 01:00
    # Down from 01:00 to 09:00: on start the missed 04:00 reset runs, once.
    morning = datetime(2026, 11, 4, 9, 0, tzinfo=LONDON)
    assert store.check(morning, LONDON, FOUR) is True
    assert store.path.read_text() == "## T\n- [ ] a #daily\n- [ ] c\n"
    store.path.write_text("## T\n- [x] a #daily\n- [ ] c\n")
    assert store.check(morning + timedelta(minutes=1), LONDON, FOUR) is False
    assert store.path.read_text() == "## T\n- [x] a #daily\n- [ ] c\n"


def test_down_for_three_days_still_resets_once(store: ListsFile) -> None:
    store.path.write_text("## T\n- [x] b\n")
    store.check(datetime(2026, 11, 1, 12, 0, tzinfo=LONDON), LONDON, FOUR)
    back = datetime(2026, 11, 4, 12, 0, tzinfo=LONDON)
    assert store.check(back, LONDON, FOUR) is True
    assert store.path.read_text() == "## T\n"
    assert recorded(store) == "2026-11-04T04:00:00+00:00"
    assert store.check(back, LONDON, FOUR) is False


def test_moving_the_hour_does_not_reset_again(store: ListsFile) -> None:
    store.path.write_text("## T\n- [x] b\n")
    store.check(datetime(2026, 11, 4, 5, 0, tzinfo=LONDON), LONDON, FOUR)
    assert store.check(datetime(2026, 11, 4, 5, 0, tzinfo=LONDON), LONDON, time(6, 0)) is False
    assert store.path.read_text() == "## T\n- [x] b\n"


def test_a_reset_with_no_file_records(store: ListsFile) -> None:
    store.record.write_text(json.dumps({"last": "2026-11-03T04:00:00+00:00"}))
    assert store.check(datetime(2026, 11, 4, 12, 0, tzinfo=LONDON), LONDON, FOUR) is True
    assert not store.path.exists()
    assert recorded(store) == "2026-11-04T04:00:00+00:00"


def test_an_unchanged_file_is_not_rewritten(store: ListsFile) -> None:
    store.path.write_text("## T\n- [ ] a\n")
    inode = store.path.stat().st_ino  # an atomic rewrite would be a new file
    store.record.write_text(json.dumps({"last": "2026-11-03T04:00:00+00:00"}))
    assert store.check(datetime(2026, 11, 4, 12, 0, tzinfo=LONDON), LONDON, FOUR) is True
    assert store.path.stat().st_ino == inode


@pytest.mark.parametrize("broken", ["not utf-8", "a directory"])
def test_an_unreadable_file_leaves_the_reset_owed(store: ListsFile, broken: str) -> None:
    store.record.write_text(json.dumps({"last": "2026-11-03T04:00:00+00:00"}))
    if broken == "a directory":
        store.path.mkdir()
    else:
        store.path.write_bytes(b"## T\n- [x] caf\xe9\n")
    now = datetime(2026, 11, 4, 12, 0, tzinfo=LONDON)
    assert store.check(now, LONDON, FOUR) is False
    assert recorded(store) == "2026-11-03T04:00:00+00:00"
    if broken == "a directory":
        store.path.rmdir()
    store.path.write_text("## T\n- [x] b\n")
    assert store.check(now + timedelta(hours=3), LONDON, FOUR) is True
    assert store.path.read_text() == "## T\n"


def test_resetter_reads_the_page_clock(store: ListsFile) -> None:
    store.path.write_text("## T\n- [x] b\n")
    store.record.write_text(json.dumps({"last": "2026-11-03T09:00:00+00:00"}))  # 04:00 in NY
    now = datetime(2026, 11, 4, 4, 30, tzinfo=UTC)  # 04:30 in London, 23:30 in New York
    york = Resetter(store, lambda: (ZoneInfo("America/New_York"), FOUR), clock=lambda: now)
    assert york.tick() is False
    london = Resetter(store, lambda: (LONDON, FOUR), clock=lambda: now)
    assert london.tick() is True
    assert store.path.read_text() == "## T\n"


def test_the_starter_is_one_empty_list() -> None:
    tasks = parse(lists.STARTER)
    assert [(t.title, t.items) for t in tasks.lists] == [("Today", [])]
