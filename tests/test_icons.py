"""Icons: MDI's names, the dataset's own, search, the default by name, uploads."""

from pathlib import Path

import pytest

from jikido import icons

MDI = frozenset({"github", "paperless", "book", "bookshelf", "notebook", "reddit"})


def test_mdi_names_come_from_the_bundled_stylesheet() -> None:
    names = icons.mdi_names()
    assert {"github", "bookshelf", "weather-sunny"} <= names and len(names) > 7000


def test_own_lists_image_files_only(tmp_path: Path) -> None:
    assert icons.own(tmp_path / "missing") == []
    for name in ["b.svg", "a.PNG", ".hidden.svg", "notes.txt"]:
        (tmp_path / name).write_text("x")
    (tmp_path / "dir.svg").mkdir()
    assert icons.own(tmp_path) == ["a.PNG", "b.svg"]


def test_default_prefers_own_then_mdi_by_key_title_and_host_prefix() -> None:
    own = ["Paperless.svg", "falcon.svg"]
    assert icons.default("attic-paperless", "Docs", own, MDI) == "Paperless.svg"
    assert icons.default("box-notes", "GitHub", own, MDI) == "github"
    assert icons.default("attic-viewer", "Falcon", own, MDI) == "falcon.svg"
    assert icons.default("x", "Nothing Here", own, MDI) is None
    assert icons.candidates("reddit", "Reddit") == ["reddit"]


def test_search_ranks_own_first_then_exact_prefix_substring() -> None:
    found = icons.search("Book", ["bookmarks.svg", "zebra.png"], MDI)
    assert found == ["bookmarks.svg", "book", "bookshelf", "notebook"]
    assert icons.search("  ", ["a.svg", "b.svg"], MDI) == ["a.svg", "b.svg"]
    assert icons.search("zz", [], MDI) == []


def test_search_stops_at_the_limit() -> None:
    many = frozenset(f"icon-{n}" for n in range(200))
    assert len(icons.search("icon", [], many)) == icons.SEARCH_LIMIT


def test_upload_is_stored_under_a_clean_name(tmp_path: Path) -> None:
    name = icons.save_upload(tmp_path, "My Logo (1).SVG", b"<?xml?><svg></svg>")
    assert name == "my-logo-1.svg"
    assert (tmp_path / name).read_bytes() == b"<?xml?><svg></svg>"
    assert (tmp_path / name).stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize(
    ("filename", "data", "message"),
    [
        ("evil.html", b"<svg>", "SVG, PNG"),
        ("!!!.png", b"x", "letter or a digit"),
        ("a.png", b"", "empty"),
        ("a.png", b"x" * (icons.MAX_UPLOAD + 1), "at most 512 KB"),
        ("a.svg", b"<html><script>", "not an SVG"),
        ("taken.svg", b"<svg/>", "already in icons/"),
    ],
)
def test_upload_refusals(tmp_path: Path, filename: str, data: bytes, message: str) -> None:
    (tmp_path / "taken.svg").write_text("<svg/>")
    with pytest.raises(icons.UploadError, match=message.replace("(", r"\(")):
        icons.save_upload(tmp_path, filename, data)
