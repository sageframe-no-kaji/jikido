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


# Sub-items: one level of checklist under an item.

SUBS = """\
## Today
- [ ] parent
  a note of the parent
  - [ ] first
    a note of first
      - [ ] a third level is a note
  - [x] second
  a later note of the parent
\t- [ ] tabbed #daily
- [ ] plain
  not a checklist
- [x] done parent
  - [ ] its sub
"""


def test_sub_items() -> None:
    tasks = parse(SUBS)
    parent, plain, done = tasks.lists[0].items
    assert [(s.text, s.ticked, s.daily, s.indent) for s in parent.subs] == [
        ("first", False, False, 2),
        ("second", True, False, 2),
        ("tabbed", False, True, 4),
    ]
    first, second, tabbed = parent.subs
    assert [tasks.lines[n] for n in first.extra] == [
        "    a note of first\n",
        "      - [ ] a third level is a note\n",
    ]
    assert second.extra == []  # a parent note at the sub-item's depth ends the sub-item
    assert parent.extra == list(range(2, 9)) and parent.end == 9
    assert [s.text for s in parent.open_subs] == ["first", "tabbed"]
    assert tabbed.raw == "tabbed #daily"
    assert plain.subs == [] and plain.extra == [10]
    assert [s.text for s in done.subs] == ["its sub"]
    assert tasks.lists[0].line == 0


def test_a_blank_line_ends_the_sub_items() -> None:
    tasks = parse("## L\n- [ ] a\n  - [ ] b\n\n  - [ ] not b's\n")
    assert [s.text for s in tasks.lists[0].items[0].subs] == ["b"]


def test_reset_with_sub_items() -> None:
    text = """\
## L
- [x] gone with all of it
  - [ ] unticked sub goes too
  note
- [x] daily parent #daily
  - [x] stays ticked
  - [ ] stays
- [ ] open parent
  - [x] ticked sub
    its note
  - [x] daily sub #daily
  parent note stays
  - [ ] open sub
"""
    assert (
        reset(parse(text))
        == """\
## L
- [ ] daily parent #daily
  - [x] stays ticked
  - [ ] stays
- [ ] open parent
  - [ ] daily sub #daily
  parent note stays
  - [ ] open sub
"""
    )


def test_mark() -> None:
    assert lists.mark("  - [X] a\n", False) == "  - [ ] a\n"
    assert lists.mark("- [X] a", True) == "- [X] a"  # already ticked: left as written
    assert lists.mark("- [ ] a\r\n", True) == "- [x] a\r\n"
    assert lists.mark("not an item\n", True) == "not an item\n"


# The page's changes. Each touches only its own lines.

LIST = """\
---
front: matter
---
## Today
- [ ] one
  note of one
- [x] two
- [ ] three
  - [ ] three-a
  - [x] three-b
    note of three-b
  - [ ] three-c
Prose in the list stays put.
- [ ] four

## Later
- [ ] later
"""


def test_add_goes_after_the_last_item_and_its_lines() -> None:
    after = lists.add(parse(LIST), "today", "  five #daily  ")
    assert after == LIST.replace("- [ ] four\n", "- [ ] four\n- [ ] five #daily\n")
    later = lists.add(parse(LIST), "later", "x")
    assert later == LIST + "- [ ] x\n"


def test_add_to_an_empty_list_goes_under_its_heading() -> None:
    assert lists.add(parse("## A\nprose\n## B\n"), "a", "x") == "## A\n- [ ] x\nprose\n## B\n"


def test_add_keeps_crlf_and_a_missing_final_newline() -> None:
    assert lists.add(parse("## A\r\n- [ ] a\r\n"), "a", "b") == "## A\r\n- [ ] a\r\n- [ ] b\r\n"
    assert lists.add(parse("## A\n- [ ] a"), "a", "b") == "## A\n- [ ] a\n- [ ] b"
    assert lists.add(parse("## A"), "a", "b") == "## A\n- [ ] b"


@pytest.mark.parametrize(
    ("text", "error"),
    [("   ", "needs some text"), ("a\nb", "one line"), ("a\rb", "one line")],
)
def test_an_item_is_one_line_of_text(text: str, error: str) -> None:
    with pytest.raises(pagefile.EditError, match=error):
        lists.add(parse(LIST), "today", text)
    with pytest.raises(pagefile.EditError, match=error):
        lists.edit(parse(LIST), "today", 0, None, text)


def test_tick_and_untick() -> None:
    tasks = parse(LIST)
    assert lists.tick(tasks, "today", 0, None, True) == LIST.replace("- [ ] one", "- [x] one")
    assert lists.tick(tasks, "today", 1, None, False) == LIST.replace("- [x] two", "- [ ] two")
    assert lists.tick(tasks, "today", 2, 1, False) == LIST.replace("[x] three-b", "[ ] three-b")
    assert lists.tick(tasks, "today", 2, 0, True) == LIST.replace("[ ] three-a", "[x] three-a")
    assert lists.tick(tasks, "today", 1, None, True) == LIST  # already ticked


def test_edit_keeps_the_box_the_indentation_and_the_ending() -> None:
    tasks = parse(LIST)
    assert lists.edit(tasks, "today", 1, None, "deux #daily") == LIST.replace(
        "- [x] two\n", "- [x] deux #daily\n"
    )
    assert lists.edit(tasks, "today", 2, 2, " c ") == LIST.replace("- [ ] three-c", "- [ ] c")
    assert lists.edit(parse("## A\r\n- [X] a\r\n"), "a", 0, None, "b") == "## A\r\n- [X] b\r\n"
    assert lists.edit(parse("## A\n\t- x\n- [ ] a"), "a", 0, None, "b") == "## A\n\t- x\n- [ ] b"


def test_delete_takes_the_item_and_its_lines() -> None:
    tasks = parse(LIST)
    assert lists.delete(tasks, "today", 0, None) == LIST.replace("- [ ] one\n  note of one\n", "")
    three = "- [ ] three\n  - [ ] three-a\n  - [x] three-b\n    note of three-b\n  - [ ] three-c\n"
    assert lists.delete(tasks, "today", 2, None) == LIST.replace(three, "")
    assert lists.delete(tasks, "today", 2, 1) == LIST.replace(
        "  - [x] three-b\n    note of three-b\n", ""
    )
    assert lists.delete(parse("## A\n- [ ] a\n- [ ] b"), "a", 1, None) == "## A\n- [ ] a"


def test_move_an_item_with_its_lines() -> None:
    tasks = parse(LIST)
    one = "- [ ] one\n  note of one\n"
    down = lists.move(tasks, "today", 0, None, 1)
    assert down == LIST.replace(one + "- [x] two\n", "- [x] two\n" + one)
    # Moved last, it goes after four; the prose between items stays where it was.
    last = lists.move(tasks, "today", 0, None, 3)
    assert last == LIST.replace(one, "").replace("- [ ] four\n", "- [ ] four\n" + one)
    up = lists.move(tasks, "today", 3, None, 0)
    assert up == LIST.replace("- [ ] four\n", "").replace(one, "- [ ] four\n" + one)
    assert lists.move(tasks, "today", 2, None, 2) == LIST


def test_move_a_sub_item_among_its_siblings() -> None:
    tasks = parse(LIST)
    b = "  - [x] three-b\n    note of three-b\n"
    assert lists.move(tasks, "today", 2, 1, 0) == LIST.replace(
        "  - [ ] three-a\n" + b, b + "  - [ ] three-a\n"
    )
    assert lists.move(tasks, "today", 2, 0, 2) == LIST.replace(
        "  - [ ] three-a\n" + b + "  - [ ] three-c\n", b + "  - [ ] three-c\n  - [ ] three-a\n"
    )


def test_move_keeps_a_missing_final_newline() -> None:
    assert lists.move(parse("## A\n- [ ] a\n- [ ] b"), "a", 1, None, 0) == "## A\n- [ ] b\n- [ ] a"


def test_indent_under_the_item_above() -> None:
    tasks = parse(LIST)
    assert lists.under(tasks, "today", 3) == 2
    # four goes under three, after three's last sub-item, with three's indentation.
    assert lists.indent(tasks, "today", 3) == LIST.replace(
        "  - [ ] three-c\nProse in the list stays put.\n- [ ] four\n",
        "  - [ ] three-c\n  - [ ] four\nProse in the list stays put.\n",
    )
    # three's nearest unticked item above is one: two, ticked and hidden, stays where it was.
    after = lists.indent(
        parse(
            LIST.replace("- [ ] three\n", "- [ ] three\n  its note\n").replace(
                "  - [ ] three-a\n  - [x] three-b\n    note of three-b\n  - [ ] three-c\n", ""
            )
        ),
        "today",
        2,
        "trois",
    )
    assert after == LIST.replace(
        "- [ ] one\n  note of one\n- [x] two\n- [ ] three\n"
        "  - [ ] three-a\n  - [x] three-b\n    note of three-b\n  - [ ] three-c\n",
        "- [ ] one\n  note of one\n  - [ ] trois\n    its note\n- [x] two\n",
    )


def test_indent_takes_its_siblings_indentation() -> None:
    text = "## A\n- [ ] a\n\t- [ ] b\n- [ ] c\n  c's note\n"
    assert (
        lists.indent(parse(text), "a", 1) == "## A\n- [ ] a\n\t- [ ] b\n\t- [ ] c\n\t  c's note\n"
    )
    assert parse(lists.indent(parse(text), "a", 1)).lists[0].items[0].subs[1].extra == [4]


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("## A\n- [ ] a\n- [ ] b\n  - [ ] c\n", "stays at the top level"),
        ("## A\n- [x] a\n- [ ] b\n", "no item above"),
    ],
)
def test_indent_refusals(text: str, error: str) -> None:
    with pytest.raises(pagefile.EditError, match=error):
        lists.indent(parse(text), "a", 1)


def test_outdent_after_the_old_item() -> None:
    tasks = parse(LIST)
    b = "  - [x] three-b\n    note of three-b\n"
    assert lists.outdent(tasks, "today", 2, 1) == LIST.replace(b, "").replace(
        "  - [ ] three-c\n", "  - [ ] three-c\n- [x] three-b\n  note of three-b\n"
    )
    assert lists.outdent(tasks, "today", 2, 2, "c") == LIST.replace(
        "  - [ ] three-c\n", "- [ ] c\n"
    )
    tabbed = "## A\n- [ ] a\n\t- [ ] b\n\t\tdeep\n"
    assert lists.outdent(parse(tabbed), "a", 0, 0) == "## A\n- [ ] a\n- [ ] b\n    deep\n"


def test_indent_then_outdent_round_trips() -> None:
    text = "## A\n- [ ] a\n- [ ] b\n  b's note\n"
    indented = lists.indent(parse(text), "a", 1)
    assert indented == "## A\n- [ ] a\n  - [ ] b\n    b's note\n"
    assert lists.outdent(parse(indented), "a", 0, 0) == text


@pytest.mark.parametrize(
    "change",
    [
        lambda t: lists.tick(t, "nowhere", 0, None, True),
        lambda t: lists.tick(t, "today", 9, None, True),
        lambda t: lists.tick(t, "today", -1, None, True),
        lambda t: lists.delete(t, "today", 0, 0),
        lambda t: lists.move(t, "today", 0, None, 7),
    ],
)
def test_a_bad_address_is_refused(change: lists.Change) -> None:
    with pytest.raises(pagefile.EditError):
        change(parse(LIST))


def test_change_writes_one_change(store: ListsFile) -> None:
    store.path.write_text(LIST)
    parsed, notices, sent = store.snapshot()
    assert parsed is not None and notices == [] and sent == lists.fingerprint(LIST.encode())
    store.change(sent, lambda t: lists.tick(t, "today", 0, None, True))
    assert store.path.read_text() == LIST.replace("- [ ] one", "- [x] one")


def test_change_refuses_an_unseen_change(store: ListsFile) -> None:
    store.path.write_text(LIST)
    seen = lists.fingerprint(store.path.read_bytes())
    store.path.write_text(LIST + "- [ ] by hand\n")
    with pytest.raises(pagefile.StaleError):
        store.change(seen, lambda t: lists.add(t, "later", "x"))
    assert store.path.read_text() == LIST + "- [ ] by hand\n"


def test_an_unchanged_result_is_not_rewritten(store: ListsFile) -> None:
    store.path.write_text(LIST)
    inode = store.path.stat().st_ino
    store.change(lists.fingerprint(LIST.encode()), lambda t: lists.tick(t, "today", 1, None, True))
    assert store.path.stat().st_ino == inode


def test_change_refusals(store: ListsFile) -> None:
    with pytest.raises(pagefile.EditError, match="there is no tasks"):
        store.change(lists.fingerprint(b""), lambda t: lists.add(t, "today", "x"))
    store.path.write_bytes(b"## Caf\xe9\n")
    with pytest.raises(pagefile.EditError, match="not UTF-8"):
        store.change(lists.fingerprint(b"## Caf\xe9\n"), lambda t: t.render())
    store.path.write_text("## T\n")
    with pytest.raises(pagefile.EditError, match="at most"):
        store.change(lists.fingerprint(b"## T\n"), lambda t: "x" * (lists.MAX_BYTES + 1))
    store.path.unlink()
    store.path.mkdir()
    with pytest.raises(pagefile.EditError, match="cannot read"):
        store.change("", lambda t: t.render())


def test_snapshot_fingerprints(store: ListsFile) -> None:
    assert store.snapshot() == (None, [], lists.fingerprint(b""))
    store.path.write_bytes(b"\xff")
    assert store.snapshot() == (None, [lists.NOT_UTF8], lists.fingerprint(b"\xff"))
    store.path.unlink()
    store.path.mkdir()
    assert store.snapshot()[2] == ""


def test_add_under_the_last_item_showing() -> None:
    tasks = parse(LIST)
    # four has no sub-items: the first takes two spaces.
    assert lists.add(tasks, "today", "four-a", under=True) == LIST.replace(
        "- [ ] four\n", "- [ ] four\n  - [ ] four-a\n"
    )
    # A ticked last item is passed over for the last one showing, whose sub-items set the lead.
    text = "## A\n- [ ] a\n\t- [ ] a1\n  note\n- [x] b\n"
    assert lists.add(parse(text), "a", "a2", under=True) == (
        "## A\n- [ ] a\n\t- [ ] a1\n  note\n\t- [ ] a2\n- [x] b\n"
    )
    with pytest.raises(pagefile.EditError, match="no item showing"):
        lists.add(parse("## A\n- [x] a\n"), "a", "x", under=True)


@pytest.mark.parametrize(
    ("text", "after"),
    [
        ("## A\n- [ ] a\n", "## A\n- [ ] a\n\n## B\n"),
        ("## A\n- [ ] a\n\n", "## A\n- [ ] a\n\n## B\n"),
        ("## A\r\n- [ ] a", "## A\r\n- [ ] a\r\n\r\n## B\r\n"),
        ("x", "x\n\n## B\n"),
        ("", lists.FORMAT + "\n## B\n"),
    ],
)
def test_new_list_goes_at_the_end(text: str, after: str) -> None:
    assert lists.new_list(parse(text), " ## B ") == after


def test_a_new_list_needs_a_name() -> None:
    with pytest.raises(pagefile.EditError, match="needs a name"):
        lists.new_list(parse(""), " ### ")


def test_the_starter_is_the_format_and_today() -> None:
    assert lists.STARTER == lists.FORMAT + "\n## Today\n"


def test_change_can_create_the_file(store: ListsFile) -> None:
    store.change(lists.fingerprint(b""), lambda t: lists.new_list(t, "A"), create=True)
    assert store.path.read_text().endswith("## A\n")
