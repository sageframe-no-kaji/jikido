"""Page writes: operations on page.yaml that keep hand comments and refuse stale versions."""

from concurrent.futures import ThreadPoolExecutor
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


def test_a_hand_written_hosts_section_is_kept(path: Path) -> None:
    hosts = "hosts:\n  # the attic machine\n  attic: {addresses: [192.0.2.10], check: false}\n"
    path.write_text(PAGE + hosts)
    text = run(path, pagefile.move_pane(0, 1, 1, 0))
    assert text.endswith(hosts)
    assert parse(text).hosts["attic"].check is False


def test_unchanged_file_round_trips(path: Path) -> None:
    assert run(path, lambda doc: None) == PAGE


def test_concurrent_settings_preserve_the_first_write(path: Path) -> None:
    version = pagefile.current_version(path)

    def save(name: str) -> str:
        try:
            pagefile.apply(path, version, pagefile.set_header({"name": name}))
        except pagefile.StaleError:
            return ""
        return name

    with ThreadPoolExecutor(max_workers=2) as pool:
        saved = list(pool.map(save, ["A", "B"]))
    assert saved.count("") == 1
    assert parse(path.read_text()).header.name == "".join(saved)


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


def test_add_item_appends_once(path: Path) -> None:
    text = run(path, pagefile.add_item("e", 0, 1))
    assert layout(text)[0][1] == ("Play", ["d", "e"])
    assert "# written by hand: keep me" in text and "# a section comment" in text
    with pytest.raises(pagefile.EditError, match="already in this group"):
        run(path, pagefile.add_item("e", 0, 1))
    with pytest.raises(pagefile.StaleError):
        run(path, pagefile.add_item("e", 5, 0))


def test_add_link_makes_a_bookmark_with_a_free_key(path: Path) -> None:
    text = run(path, pagefile.add_link("  A ", "a2.example.net", 1, 0, taken={"x"}))
    assert layout(text)[1][0] == ("Elsewhere", ["e", "a-2"])
    assert parse(text).bookmarks["a-2"].url == "https://a2.example.net"
    assert "a-2: {title: A, url: a2.example.net}" in text
    assert pagefile.slug("Anna's Archive!", set()) == "anna-s-archive"
    assert pagefile.slug("!!!", {"link"}) == "link-2"
    with pytest.raises(pagefile.EditError, match="needs a URL"):
        pagefile.add_link("B", " ", 0, 0, taken=())
    with pytest.raises(pagefile.EditError, match="invalid"):
        run(path, pagefile.add_link("Bad", "javascript:alert(1)", 0, 0, taken=()))


def test_add_link_into_a_page_with_no_bookmarks(tmp_path: Path) -> None:
    target = tmp_path / "page.yaml"
    target.write_text("columns:\n- - group: G\n")
    text = run(target, pagefile.add_link("Ebay", "https://www.ebay.com", 0, 0, taken=()))
    assert parse(text).bookmarks["ebay"].title == "Ebay"
    assert layout(text) == [[("G", ["ebay"])]]


def test_edit_item_writes_where_the_title_lives(path: Path) -> None:
    text = run(path, pagefile.edit_item("a", "Alpha", "alpha.example.net"))
    assert parse(text).bookmarks["a"].title == "Alpha"
    assert parse(text).bookmarks["a"].url == "https://alpha.example.net"
    text = run(path, pagefile.edit_item("svc", "  My  Service ", ""))
    assert parse(text).titles == {"svc": "My Service"}
    text = run(path, pagefile.edit_item("svc", "", ""))
    assert parse(text).titles == {}
    with pytest.raises(pagefile.EditError):
        run(path, pagefile.edit_item("a", "", ""))  # a bookmark keeps a title
    with pytest.raises(pagefile.EditError, match="at most"):
        pagefile.edit_item("a", "x" * 61, "")


def test_edit_item_on_a_page_service_drops_its_title_override(tmp_path: Path) -> None:
    target = tmp_path / "page.yaml"
    target.write_text("services:\n  p: {title: P, url: https://p.example.net}\ntitles:\n  p: Old\n")
    text = run(target, pagefile.edit_item("p", "Printer", ""))
    assert parse(text).services["p"].title == "Printer" and parse(text).titles == {}
    assert parse(text).services["p"].url == "https://p.example.net"


def test_delete_link_everywhere(path: Path) -> None:
    run(path, pagefile.add_item("a", 1, 0))
    run(path, pagefile.edit_item("a", "Alpha", ""))
    text = run(path, pagefile.delete_link("a"))
    assert "bookmarks" not in text  # the last bookmark gone, the section goes with it
    assert layout(text) == [[("Work", ["b", "c"]), ("Play", ["d"])], [("Elsewhere", ["e"])]]
    with pytest.raises(pagefile.StaleError):
        run(path, pagefile.delete_link("a"))


def test_delete_link_clears_its_title_and_icon(tmp_path: Path) -> None:
    target = tmp_path / "page.yaml"
    target.write_text(
        "bookmarks:\n  a: {title: A, url: https://a.example.net}\n"
        "titles: {a: AA}\nicons: {a: star}\n"
    )
    text = run(target, pagefile.delete_link("a"))
    assert parse(text).titles == {} and parse(text).icons == {}


def test_set_header_keeps_comments_and_clears_empty_fields(path: Path) -> None:
    fields = {"name": "Tyro", "timezone": "Europe/London", "latitude": 51.5, "calendar": ""}
    text = run(path, pagefile.set_header(fields))
    header = parse(text).header
    assert header.name == "Tyro" and header.timezone == "Europe/London"
    assert header.latitude == 51.5 and header.calendar is None
    assert "# the greeting" in text
    text = run(path, pagefile.set_header({"name": None}))
    assert parse(text).header.name is None
    with pytest.raises(pagefile.EditError, match="time zone"):
        run(path, pagefile.set_header({"timezone": "Mars/Olympus"}))


def test_a_section_that_is_not_a_mapping_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "page.yaml"
    target.write_text("columns:\n- - group: G\nbookmarks: [x]\n")
    with pytest.raises(pagefile.EditError, match="bookmarks is not a mapping"):
        run(target, pagefile.add_link("X", "x.example.net", 0, 0, taken=()))


def test_set_icon_and_back_to_the_default(path: Path) -> None:
    text = run(path, pagefile.set_icon("a", "github"))
    assert parse(text).icons == {"a": "github"}
    text = run(path, pagefile.set_icon("a", ""))
    assert "icons" not in text
    with pytest.raises(pagefile.EditError, match="invalid"):
        run(path, pagefile.set_icon("a", "../x.svg"))


def test_set_logo_changes_only_that_line(path: Path) -> None:
    text = run(path, pagefile.set_logo("rune.svg", ["rune.svg", "other.png"]))
    assert parse(text).header.logo == "rune.svg"
    assert text == PAGE.replace("# the greeting\n", "# the greeting\n  logo: rune.svg\n")
    text = run(path, pagefile.set_logo("other.png", ["rune.svg", "other.png"]))
    assert text == PAGE.replace("# the greeting\n", "# the greeting\n  logo: other.png\n")
    assert run(path, pagefile.set_logo("", [])) == PAGE


def test_set_logo_without_a_header(tmp_path: Path) -> None:
    target = tmp_path / "page.yaml"
    target.write_text("# mine\ncolumns: []\n")
    text = run(target, pagefile.set_logo("rune.svg", ["rune.svg"]))
    assert parse(text).header.logo == "rune.svg" and "# mine" in text
    # Removing the only header field removes the header, never leaving an empty mapping.
    assert run(target, pagefile.set_logo("", [])) == "# mine\ncolumns: []\n"
    assert run(target, pagefile.set_logo("", [])) == "# mine\ncolumns: []\n"


def test_set_logo_refuses_a_name_not_in_icons(path: Path) -> None:
    for name in ("missing.svg", "github", "../rune.svg"):
        with pytest.raises(pagefile.EditError, match="no icon called"):
            pagefile.set_logo(name, ["rune.svg"])
    assert path.read_text() == PAGE


def test_dismiss_appends_once_on_one_line(path: Path) -> None:
    run(path, pagefile.dismiss("mail"))
    text = run(path, pagefile.dismiss("flame"))
    run(path, pagefile.dismiss("mail"))
    assert "dismissed: [mail, flame]" in path.read_text()
    assert parse(text).dismissed == ["mail", "flame"]
    assert "# written by hand: keep me" in text


def test_dismissed_that_is_not_a_list_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "page.yaml"
    target.write_text("dismissed: {a: 1}\n")
    with pytest.raises(pagefile.EditError, match="dismissed is not a list"):
        run(target, pagefile.dismiss("x"))


def test_edit_item_notes(path: Path) -> None:
    text = run(path, pagefile.edit_item("svc", "", "", "  restart   it "))
    assert parse(text).notes == {"svc": "restart it"}
    text = run(path, pagefile.edit_item("svc", "Service", ""))
    assert parse(text).notes == {"svc": "restart it"}  # no note sent, the note stays
    text = run(path, pagefile.edit_item("svc", "Service", "", ""))
    assert "notes" not in text
    run(path, pagefile.edit_item("svc", "Service", "", ""))  # nothing to remove
    with pytest.raises(pagefile.EditError, match="a note is at most"):
        pagefile.edit_item("svc", "", "", "x" * 201)


def test_delete_link_clears_its_note(tmp_path: Path) -> None:
    target = tmp_path / "page.yaml"
    target.write_text("bookmarks:\n  a: {title: A, url: https://a.example.net}\nnotes: {a: hi}\n")
    assert "notes" not in run(target, pagefile.delete_link("a"))
