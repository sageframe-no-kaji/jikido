"""Page writes: operations on page.yaml that keep hand comments and refuse stale versions."""

from pathlib import Path

import pytest

from jikido import pagefile
from jikido.page import parse

PAGE = """\
# written by hand: keep me
header:
  name: Ada   # the greeting
columns:
- - group: Work
    items: [a, b, c]
  - group: Play
    items: [d]
- - group: Elsewhere
    items: [e]
bookmarks:
  # a section comment
  a: {title: A, url: https://a.example.net}
"""


@pytest.fixture
def path(tmp_path: Path) -> Path:
    target = tmp_path / "page.yaml"
    target.write_text(PAGE)
    target.chmod(0o640)
    return target


def run(path: Path, operation: pagefile.Operation) -> str:
    pagefile.apply(path, pagefile.current_version(path), operation)
    return path.read_text()


def layout(text: str) -> list[list[tuple[str, list[str]]]]:
    return [[(g.group, g.items) for g in column] for column in parse(text).columns]


def test_unchanged_file_round_trips(path: Path) -> None:
    assert run(path, lambda doc: None) == PAGE


def test_move_pane_keeps_comments_and_mode(path: Path) -> None:
    text = run(path, pagefile.move_pane(0, 1, 1, 0))
    assert layout(text) == [[("Work", ["a", "b", "c"])], [("Play", ["d"]), ("Elsewhere", ["e"])]]
    for comment in ["# written by hand: keep me", "# the greeting", "# a section comment"]:
        assert comment in text
    assert path.stat().st_mode & 0o777 == 0o640


def test_move_pane_within_a_column(path: Path) -> None:
    text = run(path, pagefile.move_pane(0, 0, 0, 1))
    assert [g for g, _ in layout(text)[0]] == ["Play", "Work"]


def test_move_item_between_groups_and_within(path: Path) -> None:
    text = run(path, pagefile.move_item("a", 0, 0, 0, 1, 0, 1))
    assert layout(text)[0][0][1] == ["b", "c"]
    assert layout(text)[1][0][1] == ["e", "a"]
    text = run(path, pagefile.move_item("c", 0, 0, 1, 0, 0, 0))
    assert layout(text)[0][0][1] == ["c", "b"]
    assert "items: [c, b]" in text


def test_groups_add_rename_remove(path: Path) -> None:
    text = run(path, pagefile.add_group(1, "  New   one "))
    assert layout(text)[1][-1] == ("New one", [])
    text = run(path, pagefile.add_group(2, "Third column"))
    assert layout(text)[2] == [("Third column", [])]
    text = run(path, pagefile.rename_group(0, 1, "Games"))
    assert layout(text)[0][1][0] == "Games"
    text = run(path, pagefile.remove_group(0, 0))
    assert [g for g, _ in layout(text)[0]] == ["Games"]
    text = run(path, pagefile.remove_item("e", 1, 0, 0))
    assert layout(text)[1][0] == ("Elsewhere", [])


def test_into_an_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "page.yaml"
    text = run(path, pagefile.add_group(0, "First"))
    assert layout(text) == [[("First", [])]]
    assert path.stat().st_mode & 0o777 == 0o644
    run(path, lambda doc: doc["columns"][0][0].pop("items"))
    text = run(path, pagefile.remove_group(0, 0))
    assert layout(text) == [[]]


def test_group_without_items_gains_a_list(path: Path) -> None:
    run(path, lambda doc: doc["columns"][0][1].pop("items"))
    text = run(path, pagefile.move_item("a", 0, 0, 0, 0, 1, 0))
    assert layout(text)[0][1] == ("Play", ["a"])


def test_a_hand_edit_in_between_is_stale(path: Path) -> None:
    seen = pagefile.current_version(path)
    path.write_text(PAGE.replace("Ada", "Grace"))
    with pytest.raises(pagefile.StaleError):
        pagefile.apply(path, seen, pagefile.move_pane(0, 0, 1, 0))
    assert "Grace" in path.read_text()


@pytest.mark.parametrize(
    "operation",
    [
        pagefile.move_pane(5, 0, 0, 0),
        pagefile.move_pane(0, 9, 0, 0),
        pagefile.move_pane(0, 0, 7, 0),
        pagefile.move_pane(-1, 0, 0, 0),
        pagefile.move_item("z", 0, 0, 0, 1, 0, 0),
        pagefile.move_item("a", 0, 0, 5, 1, 0, 0),
        pagefile.remove_item("b", 0, 0, 0),
        pagefile.rename_group(3, 0, "X"),
        pagefile.add_group(4, "X"),
    ],
)
def test_positions_that_no_longer_exist_are_stale(
    path: Path, operation: pagefile.Operation
) -> None:
    with pytest.raises(pagefile.StaleError):
        run(path, operation)
    assert path.read_text() == PAGE


def test_bad_titles_and_bad_results_are_refused(path: Path) -> None:
    with pytest.raises(pagefile.EditError, match="1 to 60"):
        pagefile.add_group(0, "   ")
    with pytest.raises(pagefile.EditError, match="1 to 60"):
        pagefile.rename_group(0, 0, "x" * 61)
    with pytest.raises(pagefile.EditError, match="invalid"):
        run(path, lambda doc: doc.__setitem__("colums", []))
    assert path.read_text() == PAGE


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("- a list\n", "not a mapping"),
        ("columns: {a: 1}\n", "columns is not a list"),
        ("columns:\n- - group: G\n    items: {a: 1}\n", "items is not a list"),
    ],
)
def test_malformed_files_are_refused(tmp_path: Path, text: str, problem: str) -> None:
    path = tmp_path / "page.yaml"
    path.write_text(text)
    with pytest.raises(pagefile.EditError, match=problem):
        run(path, pagefile.move_item("a", 0, 0, 0, 0, 0, 0))


def test_column_entry_that_is_not_a_group_is_stale(tmp_path: Path) -> None:
    path = tmp_path / "page.yaml"
    path.write_text("columns:\n- [just, text]\n")
    with pytest.raises(pagefile.StaleError):
        run(path, pagefile.rename_group(0, 0, "X"))
