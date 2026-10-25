"""Writes into the dataset. Every write lands whole or not at all."""

import os
import shutil
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path, PurePosixPath

PAGE_SUFFIXES = frozenset(
    {".html", ".htm", ".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".txt"}
)
MAX_PAGE_FILES = 500
MAX_PAGE_BYTES = 20 * 1024 * 1024


class PagesError(ValueError):
    """A pushed page set that cannot be stored; the message says why."""


def write_atomic(path: Path, data: bytes) -> None:
    """Replace path with data; a reader sees the old file or the new one, never half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)


def safe_member_path(name: str) -> PurePosixPath:
    """A tar member's path, refused if it could land outside its set or is not a page file."""
    path = PurePosixPath(name)
    parts = [p for p in path.parts if p != "."]
    if path.is_absolute() or not parts or ".." in parts:
        raise PagesError(f"refused path {name!r}")
    clean = PurePosixPath(*parts)
    if clean.suffix.lower() not in PAGE_SUFFIXES:
        raise PagesError(f"refused file type {name!r}")
    return clean


def read_archive(archive: bytes) -> list[tuple[PurePosixPath, bytes]]:
    """Every file in a gzipped tar of pages, checked before any of it is written."""
    try:
        with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as tar:
            members = [m for m in tar.getmembers() if not m.isdir()]
            if not members:
                raise PagesError("the archive holds no files")
            if len(members) > MAX_PAGE_FILES:
                raise PagesError(f"{len(members)} files; the limit is {MAX_PAGE_FILES}")
            if sum(m.size for m in members) > MAX_PAGE_BYTES:
                raise PagesError(f"larger than {MAX_PAGE_BYTES} bytes unpacked")
            files: list[tuple[PurePosixPath, bytes]] = []
            for member in members:
                if not member.isfile():
                    raise PagesError(f"refused {member.name!r}: only regular files")
                path = safe_member_path(member.name)
                stream = tar.extractfile(member)
                assert stream is not None  # a regular file always has a stream
                files.append((path, stream.read()))
            return files
    except (tarfile.TarError, OSError) as exc:
        raise PagesError(f"not a gzipped tar archive: {exc}") from exc


def store_pages(docs_dir: Path, set_name: str, archive: bytes) -> int:
    """Unpack a page set into docs/<set_name>, replacing the previous set whole."""
    files = read_archive(archive)
    docs_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=docs_dir, prefix=f".{set_name}."))
    for path, data in files:
        target = staging / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    final = docs_dir / set_name
    retired = docs_dir / f".{set_name}.retired"
    if final.exists():
        final.rename(retired)
    staging.rename(final)
    shutil.rmtree(retired, ignore_errors=True)
    return len(files)
