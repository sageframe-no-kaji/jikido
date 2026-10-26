"""Icons: Material Design Icons bundled with Jikidō, and the user's own in the dataset's icons/.

An item's icon is its `icons:` entry in page.yaml. With none, it is the user's icon or the MDI
icon named like the item, found when the page is drawn and never written.
"""

import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path, PurePath

from jikido.page import IMAGE_SUFFIXES
from jikido.storage import write_atomic

MDI_CSS = Path(__file__).parent / "static" / "mdi" / "css" / "materialdesignicons.min.css"
MAX_UPLOAD = 512 * 1024
SEARCH_LIMIT = 60


class UploadError(ValueError):
    """An icon that cannot be stored; the message says why."""


def words(text: str) -> str:
    """Lower-case words joined by `-`: how icon files and new keys are named."""
    return "-".join(re.findall(r"[a-z0-9]+", text.lower()))


@cache
def mdi_names() -> frozenset[str]:
    """Every icon name in the bundled MDI stylesheet."""
    return frozenset(re.findall(r"\.mdi-([a-z0-9-]+)::before", MDI_CSS.read_text()))


def own(icons_dir: Path) -> list[str]:
    """The image files in the dataset's icons/, by name."""
    try:
        found = [
            path.name
            for path in icons_dir.iterdir()
            if path.is_file()
            and not path.name.startswith(".")
            and path.suffix.lower() in IMAGE_SUFFIXES
        ]
    except FileNotFoundError:
        return []
    return sorted(found)


def candidates(key: str, title: str) -> list[str]:
    """The names an item answers to: its key, its title, its key after the host prefix."""
    names = [key.lower(), words(title)]
    if "-" in key:
        names.append(key.split("-", 1)[1].lower())
    return [name for name in dict.fromkeys(names) if name]


def default(key: str, title: str, files: Iterable[str], mdi: frozenset[str]) -> str | None:
    """The icon named like the item: the user's own first, then MDI's."""
    stems = {PurePath(name).stem.lower(): name for name in files}
    names = candidates(key, title)
    for name in names:
        if name in stems:
            return stems[name]
    for name in names:
        if name in mdi:
            return name
    return None


def search(query: str, files: Iterable[str], mdi: frozenset[str]) -> list[str]:
    """Icons matching query: the user's own first, then MDI's; exact, prefix, then substring."""
    needle = words(query)
    if not needle:
        return list(files)[:SEARCH_LIMIT]

    def tiers(names: Iterable[str], stem: bool) -> list[str]:
        ranked: list[list[str]] = [[], [], []]
        for name in sorted(names):
            plain = PurePath(name).stem.lower() if stem else name
            if plain == needle:
                ranked[0].append(name)
            elif plain.startswith(needle):
                ranked[1].append(name)
            elif needle in plain:
                ranked[2].append(name)
        return [name for tier in ranked for name in tier]

    return (tiers(files, stem=True) + tiers(mdi, stem=False))[:SEARCH_LIMIT]


def save_upload(icons_dir: Path, filename: str, data: bytes) -> str:
    """Store an uploaded icon under a clean name; the name it was stored under."""
    path = PurePath(filename)
    suffix = path.suffix.lower()
    stem = words(path.stem)
    if suffix not in IMAGE_SUFFIXES:
        raise UploadError("an icon is an SVG, PNG, JPEG, WebP or ICO file")
    if not stem:
        raise UploadError("the file name needs a letter or a digit")
    if not data:
        raise UploadError("the file is empty")
    if len(data) > MAX_UPLOAD:
        raise UploadError(f"an icon is at most {MAX_UPLOAD // 1024} KB")
    if suffix == ".svg" and b"<svg" not in data[:4096].lower():
        raise UploadError("that is not an SVG file")
    name = stem + suffix
    target = icons_dir / name
    if target.exists():
        raise UploadError(f"an icon called {name} is already in icons/")
    write_atomic(target, data)
    target.chmod(0o644)
    return name
