"""Page writes: one small operation at a time, applied to page.yaml as it is now.

ruamel.yaml's round-trip mode keeps every comment written by hand. The browser sends the version
of the file it rendered; if the file changed since (a hand edit), the write is refused. The result
is checked against the schema before it replaces the file, whole, with the file's mode kept.
"""

import hashlib
import io
from collections.abc import Callable
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from jikido import page
from jikido.storage import write_atomic

MAX_TITLE = 60

Operation = Callable[[CommentedMap], None]


class StaleError(Exception):
    """page.yaml changed since the page read it."""


class EditError(ValueError):
    """An edit that cannot be applied; the message says why."""


def version(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def current_version(path: Path) -> str:
    try:
        return version(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return version("")


def yaml() -> YAML:
    handler = YAML()
    handler.preserve_quotes = True
    handler.width = 4096
    handler.indent(mapping=2, sequence=2, offset=0)
    return handler


def flow(items: list[str]) -> CommentedSeq:
    seq = CommentedSeq(items)
    seq.fa.set_flow_style()
    return seq


def apply(path: Path, sent: str, operation: Callable[[CommentedMap], None]) -> None:
    """Apply one operation to page.yaml if it is still the version the page read."""
    try:
        text = path.read_text(encoding="utf-8")
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        text, mode = "", 0o644
    if version(text) != sent:
        raise StaleError
    doc = yaml().load(text) or CommentedMap()
    if not isinstance(doc, CommentedMap):
        raise EditError("page.yaml is not a mapping; fix it by hand")
    operation(doc)
    out = io.StringIO()
    yaml().dump(doc, out)
    try:
        page.parse(out.getvalue())
    except ValueError as exc:
        raise EditError(f"the edit would make page.yaml invalid: {exc}") from exc
    write_atomic(path, out.getvalue().encode())
    path.chmod(mode)


def columns(doc: CommentedMap) -> CommentedSeq:
    if "columns" not in doc or doc["columns"] is None:
        doc["columns"] = CommentedSeq()
    cols = doc["columns"]
    if not isinstance(cols, CommentedSeq):
        raise EditError("columns is not a list")
    return cols


def pane(doc: CommentedMap, col: int, index: int) -> CommentedMap:
    try:
        found = columns(doc)[col][index]
    except (IndexError, TypeError) as exc:
        raise StaleError from exc
    if col < 0 or index < 0 or not isinstance(found, CommentedMap):
        raise StaleError
    return found


def items(group: CommentedMap) -> CommentedSeq:
    if group.get("items") is None:
        group["items"] = flow([])
    found = group["items"]
    if not isinstance(found, CommentedSeq):
        raise EditError("a group's items is not a list")
    found.fa.set_flow_style()  # a group's items are always written on one line
    return found


def title(text: str) -> str:
    text = " ".join(text.split())
    if not text or len(text) > MAX_TITLE:
        raise EditError(f"a group title is 1 to {MAX_TITLE} characters")
    return text


def move_pane(from_col: int, from_index: int, to_col: int, to_index: int) -> Operation:
    def operation(doc: CommentedMap) -> None:
        moving = pane(doc, from_col, from_index)
        cols = columns(doc)
        if not 0 <= to_col < len(cols):
            raise StaleError
        cols[from_col].pop(from_index)
        cols[to_col].insert(min(max(to_index, 0), len(cols[to_col])), moving)

    return operation


def move_item(
    key: str, from_col: int, from_index: int, from_pos: int, to_col: int, to_index: int, to_pos: int
) -> Operation:
    def operation(doc: CommentedMap) -> None:
        source = items(pane(doc, from_col, from_index))
        target = items(pane(doc, to_col, to_index))
        if not 0 <= from_pos < len(source) or source[from_pos] != key:
            raise StaleError
        source.pop(from_pos)
        target.insert(min(max(to_pos, 0), len(target)), key)

    return operation


def remove_item(key: str, col: int, index: int, pos: int) -> Operation:
    def operation(doc: CommentedMap) -> None:
        source = items(pane(doc, col, index))
        if not 0 <= pos < len(source) or source[pos] != key:
            raise StaleError
        source.pop(pos)

    return operation


def add_group(col: int, name: str) -> Operation:
    clean = title(name)

    def operation(doc: CommentedMap) -> None:
        cols = columns(doc)
        if col == len(cols):
            cols.append(CommentedSeq())
        if not 0 <= col < len(cols):
            raise StaleError
        cols[col].append(CommentedMap([("group", clean), ("items", flow([]))]))

    return operation


def rename_group(col: int, index: int, name: str) -> Operation:
    clean = title(name)

    def operation(doc: CommentedMap) -> None:
        pane(doc, col, index)["group"] = clean

    return operation


def remove_group(col: int, index: int) -> Operation:
    def operation(doc: CommentedMap) -> None:
        pane(doc, col, index)
        columns(doc)[col].pop(index)

    return operation
