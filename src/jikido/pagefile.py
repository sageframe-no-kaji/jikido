"""Page writes: one small operation at a time, applied to page.yaml as it is now.

ruamel.yaml's round-trip mode keeps every comment written by hand. The browser sends the version
of the file it rendered; if the file changed since (a hand edit), the write is refused. The result
is checked against the schema before it replaces the file, whole, with the file's mode kept.
"""

import hashlib
import io
import threading
from collections.abc import Callable, Collection, Mapping
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from jikido import icons, page
from jikido.storage import write_atomic

MAX_TITLE = 60
MAX_NOTE = 200

Operation = Callable[[CommentedMap], None]
_page_lock = threading.Lock()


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
    # The server runs writes on worker threads. Check the version and write as one operation.
    with _page_lock:
        _apply(path, sent, operation)


def _apply(path: Path, sent: str, operation: Callable[[CommentedMap], None]) -> None:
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
    prune(doc)
    out = io.StringIO()
    yaml().dump(doc, out)
    try:
        page.parse(out.getvalue())
    except ValueError as exc:
        raise EditError(f"the edit would make page.yaml invalid: {exc}") from exc
    write_atomic(path, out.getvalue().encode())
    path.chmod(mode)


def prune(doc: CommentedMap) -> None:
    """Drop an item section left empty: ruamel writes an empty mapping under a comment as
    YAML it cannot read back."""
    for name in ("bookmarks", "services", "titles", "icons", "notes"):
        if isinstance(doc.get(name), CommentedMap) and not doc[name]:
            del doc[name]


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


def mapping(doc: CommentedMap, name: str) -> CommentedMap:
    """A top-level mapping (`bookmarks`, `titles`, `header`…), made if it is missing."""
    if doc.get(name) is None:
        doc[name] = CommentedMap()
    found = doc[name]
    if not isinstance(found, CommentedMap):
        raise EditError(f"{name} is not a mapping")
    return found


def slug(text: str, taken: Collection[str]) -> str:
    """A key for a new link: the title in lower case, words joined by `-`, unique."""
    base = icons.words(text) or "link"
    key, n = base, 1
    while key in taken:
        n += 1
        key = f"{base}-{n}"
    return key


def add_item(key: str, col: int, index: int) -> Operation:
    def operation(doc: CommentedMap) -> None:
        target = items(pane(doc, col, index))
        if key in target:
            raise EditError(f"{key!r} is already in this group")
        target.append(key)

    return operation


def add_link(name: str, url: str, col: int, index: int, taken: Collection[str]) -> Operation:
    clean = title(name)
    if not url.strip():
        raise EditError("a link needs a URL")

    def operation(doc: CommentedMap) -> None:
        target = items(pane(doc, col, index))
        bookmarks = mapping(doc, "bookmarks")
        key = slug(clean, set(taken) | set(bookmarks) | set(mapping(doc, "services")))
        entry = CommentedMap([("title", clean), ("url", url.strip())])
        entry.fa.set_flow_style()
        bookmarks[key] = entry
        target.append(key)

    return operation


def edit_item(key: str, name: str, url: str, note: str | None = None) -> Operation:
    """Change an item's title where it comes from; a bookmark's or page service's URL too.
    A note, when given, is what act-now says to do when the item is red; empty removes it."""
    clean = " ".join(name.split())
    if len(clean) > MAX_TITLE:
        raise EditError(f"a title is at most {MAX_TITLE} characters")
    said = None if note is None else " ".join(note.split())
    if said is not None and len(said) > MAX_NOTE:
        raise EditError(f"a note is at most {MAX_NOTE} characters")

    def operation(doc: CommentedMap) -> None:
        if said:
            mapping(doc, "notes")[key] = said
        elif said is not None and isinstance(doc.get("notes"), CommentedMap):
            doc["notes"].pop(key, None)
        for kind in ("bookmarks", "services"):
            entries = doc.get(kind)
            if isinstance(entries, CommentedMap) and key in entries:
                entry = entries[key]
                entry["title"] = title(clean)
                if url.strip():
                    entry["url"] = url.strip()
                titles = doc.get("titles")
                if isinstance(titles, CommentedMap):
                    titles.pop(key, None)
                return
        titles = mapping(doc, "titles")
        if clean:
            titles[key] = clean
        else:
            titles.pop(key, None)

    return operation


def delete_link(key: str) -> Operation:
    """A bookmark gone entirely: its entry, its title, icon and note, and every group's
    mention."""

    def operation(doc: CommentedMap) -> None:
        bookmarks = doc.get("bookmarks")
        if not isinstance(bookmarks, CommentedMap) or key not in bookmarks:
            raise StaleError
        del bookmarks[key]
        for name in ("titles", "icons", "notes"):
            found = doc.get(name)
            if isinstance(found, CommentedMap):
                found.pop(key, None)
        for column in columns(doc):
            for group in column:
                held = items(group)
                while key in held:
                    held.remove(key)

    return operation


def set_header(fields: Mapping[str, object]) -> Operation:
    """Save settings together. Only touch the optional camera section if supplied."""

    def operation(doc: CommentedMap) -> None:
        header = mapping(doc, "header")
        for name, value in fields.items():
            if name == "cameras":
                if value is None:
                    doc.pop(name, None)
                else:
                    doc[name] = value
            elif value is None or value == "":
                header.pop(name, None)
            else:
                header[name] = value

    return operation


def set_logo(name: str, available: Collection[str]) -> Operation:
    """Set the header's logo to one of the dataset's own icons; an empty name removes it.
    A name not among them is refused before page.yaml is read."""
    if name and name not in available:
        raise EditError(f"no icon called {name} in icons/")

    def operation(doc: CommentedMap) -> None:
        if name:
            mapping(doc, "header")["logo"] = name
            return
        header = doc.get("header")
        if isinstance(header, CommentedMap):
            header.pop("logo", None)
            if not header:
                del doc["header"]

    return operation


def set_icon(key: str, name: str) -> Operation:
    """Give an item an icon; an empty name removes the entry, so the default by name shows."""

    def operation(doc: CommentedMap) -> None:
        icons = mapping(doc, "icons")
        if name:
            icons[key] = name
        else:
            icons.pop(key, None)

    return operation


def dismiss(key: str) -> Operation:
    """Take a service out of the new-services pane for good."""

    def operation(doc: CommentedMap) -> None:
        if doc.get("dismissed") is None:
            doc["dismissed"] = flow([])
        dismissed = doc["dismissed"]
        if not isinstance(dismissed, CommentedSeq):
            raise EditError("dismissed is not a list")
        dismissed.fa.set_flow_style()
        if key not in dismissed:
            dismissed.append(key)

    return operation
