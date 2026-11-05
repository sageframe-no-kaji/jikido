"""page.yaml: the schema, URL handling, and the last good parse."""

from datetime import time
from pathlib import Path

import pytest

from jikido.page import Page, PageStore, link, parse

GOOD = """\
# a comment written by hand
header:
  name: Ada
  timezone: Europe/London
  units: imperial
links:
  domain: example.net
  search: https://search.example.net/search?q={query}
columns:
  - - group: Work
      items: [paperless, vine]
bookmarks:
  vine: {title: Amazon Vine, url: example.com/vine}
services:
  printer: {title: Printer, url: http://printer.example.net}
titles:
  paperless: Paperless
icons:
  paperless: paperless.svg
  vine: sprout
"""


def test_parse_good() -> None:
    page = parse(GOOD)
    assert page.header.name == "Ada"
    assert page.header.zone.key == "Europe/London"
    assert page.columns[0][0].items == ["paperless", "vine"]
    assert page.bookmarks["vine"].url == "https://example.com/vine"
    assert page.services["printer"].check is True
    assert page.titles == {"paperless": "Paperless"}
    assert page.icons == {"paperless": "paperless.svg", "vine": "sprout"}


def test_parse_empty_is_defaults() -> None:
    assert parse("") == Page()
    assert parse("# nothing yet\n").links.pattern == "https://{name}.{domain}"


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("header: [", "not valid YAML"),
        ("- a list\n", "mapping at the top level"),
        ("headr: {}\n", "headr: Extra inputs are not permitted"),
        ("header: {timezone: Mars/Olympus}\n", "unknown time zone"),
        ("links: {pattern: 'https://{domain}'}\n", "pattern must contain {name}"),
        ("links: {search: 'https://s.example.net/'}\n", "search must contain {query}"),
        ("bookmarks: {x: {title: X, url: 'javascript:alert(1)'}}\n", "refused URL scheme"),
        ("columns: [[{group: G, items: [a], colour: red}]]\n", "columns.0.0.colour"),
        ("icons: {a: ../page.yaml}\n", "not an icon name"),
        ("icons: {a: 'x\" onerror'}\n", "not an icon name"),
        ("hosts: {box: {addresses: []}}\n", "hosts.box.addresses"),
        ("hosts: {box: {addresses: [192.0.2.1], status: active}}\n", "hosts.box.status"),
    ],
)
def test_parse_refuses(text: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem.replace("{", r"\{").replace("}", r"\}")):
        parse(text)


@pytest.mark.parametrize(
    ("written", "url"),
    [
        ("example.com/vine", "https://example.com/vine"),
        ("  http://a.example.net  ", "http://a.example.net"),
        ("ssh://box.example.net", "ssh://box.example.net"),
        ("mailto:ada@example.net", "mailto:ada@example.net"),
    ],
)
def test_link(written: str, url: str) -> None:
    assert link(written) == url


def test_store_without_file(tmp_path: Path) -> None:
    assert PageStore(tmp_path / "page.yaml").load() == (Page(), [])


def test_store_keeps_last_good(tmp_path: Path) -> None:
    path = tmp_path / "page.yaml"
    store = PageStore(path)
    path.write_text(GOOD)
    good, notices = store.load()
    assert notices == []
    path.write_text("header: {nmae: Ada}\n")
    page, notices = store.load()
    assert page == good
    assert "header.nmae" in notices[0]
    assert "last good version" in notices[0]


def test_store_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "page.yaml"
    path.mkdir()
    page, notices = PageStore(path).load()
    assert page == Page()
    assert notices[0].startswith("page.yaml: cannot read")


def test_widgets() -> None:
    assert Page().widgets.sides() == {"left": ["act-now", "maintenance", "reports"], "right": []}
    moved = parse("widgets: {right: [act-now]}\n").widgets
    assert moved.sides() == {"left": ["maintenance", "reports"], "right": ["act-now"]}
    named = parse("widgets: {left: [report:backups], right: [maintenance]}\n").widgets
    assert named.sides() == {"left": ["act-now", "report:backups"], "right": ["maintenance"]}


def test_lists_not_placed_go_on_the_right_in_file_order() -> None:
    widgets = parse("widgets: {left: [list:sageframe-next], right: [maintenance]}\n").widgets
    assert widgets.sides(["today", "sageframe-next", "later"]) == {
        "left": ["act-now", "list:sageframe-next", "reports"],
        "right": ["maintenance", "list:today", "list:later"],
    }
    assert Page().widgets.sides(["today"])["right"] == ["list:today"]


def test_lists_reset() -> None:
    assert Page().lists.reset == "04:00"
    assert Page().lists.at == time(4, 0)
    assert parse('lists: {reset: "06:30"}\n').lists.at == time(6, 30)
    assert parse("lists: {reset: 04:00}\n").lists.at == time(4, 0)
    assert parse("lists: {reset: 14:30}\n").lists.at == time(14, 30)  # YAML 1.1 reads 870


@pytest.mark.parametrize(
    "text", ['lists: {reset: "4am"}\n', 'lists: {reset: "24:00"}\n', "lists: {reset: true}\n"]
)
def test_lists_reset_refused(text: str) -> None:
    with pytest.raises(ValueError, match=r"lists\.reset"):
        parse(text)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("widgets: {left: [act-now], right: [act-now]}\n", "placed more than once: act-now"),
        ("widgets: {left: [clock]}\n", "widgets.left.0"),
        ("widgets: {left: [reports], right: [report:backups]}\n", "not both"),
        ("widgets: {top: []}\n", "widgets.top"),
        ("widgets: {right: [list:Today]}\n", "list:<list>"),
        ("widgets: {right: [list:today, list:today]}\n", "placed more than once: list:today"),
        ("lists: {hour: 4}\n", "lists.hour"),
    ],
)
def test_widgets_refused(text: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        parse(text)


def test_message_every() -> None:
    assert Page().header.message_every == 1440
    assert parse("header: {message_every: 240}\n").header.message_every == 240
    with pytest.raises(ValueError, match=r"header\.message_every"):
        parse("header: {message_every: 0}\n")
