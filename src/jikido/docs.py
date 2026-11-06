"""Page sets, served under /docs/ at the paths they were sent with.

Pushed sets are written only by the intake, each replaced whole. One set, `pages`, belongs to
the page: single HTML files uploaded from the menu in edit mode, each with the menu name it was
given, kept in `pages/.names.json`.
"""

import html
import json
import mimetypes
import re
from pathlib import Path, PurePath

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from jikido.config import Settings
from jikido.icons import words
from jikido.storage import write_atomic

TITLE = re.compile(r"<title>\s*([^<]*?)\s*</title>", re.IGNORECASE)
UPLOADS = "pages"
NAMES = ".names.json"
UPLOAD_SUFFIXES = frozenset({".html", ".htm"})
MAX_UPLOAD = 5 * 1024 * 1024
MAX_NAME = 100


class UploadError(ValueError):
    """An uploaded page that cannot be stored or removed; the message says why."""


def page_sets(docs_dir: Path) -> list[str]:
    if not docs_dir.is_dir():
        return []
    return sorted(p.name for p in docs_dir.iterdir() if p.is_dir() and p.name[0] != ".")


def title_of(path: Path) -> str:
    """A page's own `<title>`, or its file name without the suffix when it has none."""
    head = path.read_bytes()[:8192].decode("utf-8", errors="replace")
    match = TITLE.search(head)
    return html.unescape(match.group(1)) if match and match.group(1) else path.stem


def pages(docs_dir: Path) -> list[tuple[str, list[tuple[str, str]]]]:
    """Every HTML page in every pushed set, as (set, [(title, href)])."""
    found: list[tuple[str, list[tuple[str, str]]]] = []
    for name in page_sets(docs_dir):
        if name == UPLOADS:
            continue
        root = docs_dir / name
        entries = [
            (title_of(path), f"/docs/{name}/{path.relative_to(root).as_posix()}")
            for path in sorted(root.rglob("*.htm*"))
            if path.is_file()
        ]
        if entries:
            found.append((name, entries))
    return found


def names(docs_dir: Path) -> dict[str, str]:
    """The menu names given at upload, by file name; a missing or broken file gives none."""
    try:
        data = json.loads((docs_dir / UPLOADS / NAMES).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def uploads(docs_dir: Path) -> list[tuple[str, str, str]]:
    """The uploaded pages, as (menu name, href, file name), by name. A file with no name
    given, such as one copied in by hand, shows by its title."""
    root = docs_dir / UPLOADS
    if not root.is_dir():
        return []
    given = names(docs_dir)
    found = [
        (given.get(path.name) or title_of(path), f"/docs/{UPLOADS}/{path.name}", path.name)
        for path in root.iterdir()
        if path.is_file() and path.suffix.lower() in UPLOAD_SUFFIXES
    ]
    return sorted(found, key=lambda entry: (entry[0].casefold(), entry[2]))


def write_names(docs_dir: Path, given: dict[str, str]) -> None:
    text = json.dumps(dict(sorted(given.items())), ensure_ascii=False, indent=2) + "\n"
    write_atomic(docs_dir / UPLOADS / NAMES, text.encode())


def save_upload(docs_dir: Path, filename: str, name: str, data: bytes) -> str:
    """Store an uploaded page under its menu name, cleaned; the file name it was stored as."""
    label = " ".join(name.split())
    stem = words(label)
    if PurePath(filename).suffix.lower() not in UPLOAD_SUFFIXES:
        raise UploadError("a page is an .html file")
    if not stem:
        raise UploadError("the name needs a letter or a digit")
    if len(label) > MAX_NAME:
        raise UploadError(f"a name is at most {MAX_NAME} characters")
    if not data:
        raise UploadError("the file is empty")
    if len(data) > MAX_UPLOAD:
        raise UploadError(f"a page is at most {MAX_UPLOAD // (1024 * 1024)} MB")
    stored = stem + ".html"
    target = docs_dir / UPLOADS / stored
    if target.exists():
        raise UploadError(f"a page called {stored} is already in pages")
    write_atomic(target, data)
    target.chmod(0o644)
    write_names(docs_dir, names(docs_dir) | {stored: label})
    return stored


def remove_upload(docs_dir: Path, filename: str) -> None:
    """Remove one uploaded page and its name."""
    target = docs_dir / UPLOADS / filename
    plain = "/" not in filename and not filename.startswith(".")
    if not plain or target.suffix.lower() not in UPLOAD_SUFFIXES or not target.is_file():
        raise UploadError(f"no page called {filename} in pages")
    target.unlink()
    given = names(docs_dir)
    if given.pop(filename, None) is not None:
        write_names(docs_dir, given)


def make_router(settings: Settings) -> APIRouter:
    """Routes that read docs/ in the dataset and nothing else."""
    docs_dir = settings.data_dir / "docs"
    router = APIRouter(prefix="/docs")

    @router.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        items = "".join(
            f'<li><a href="{html.escape(s)}/">{html.escape(s)}</a></li>'
            for s in page_sets(docs_dir)
        )
        return HTMLResponse(f"<!doctype html><title>Pages</title><ul>{items}</ul>")

    @router.get("/{set_name}/{path:path}")
    def page(set_name: str, path: str) -> FileResponse:
        if set_name not in page_sets(docs_dir):
            raise HTTPException(404)
        root = (docs_dir / set_name).resolve()
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            raise HTTPException(404)
        if set_name == UPLOADS and target == root / NAMES:
            raise HTTPException(404)
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            raise HTTPException(404)
        media_type, _ = mimetypes.guess_type(target.name)
        return FileResponse(target, media_type=media_type or "application/octet-stream")

    return router
