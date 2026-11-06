"""Serving pushed page sets read-only under /docs/."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jikido import docs
from jikido.config import Settings
from tests.conftest import AUTH, make_tar


def push(client: TestClient) -> None:
    archive = make_tar({"index.html": b"home", "sub/index.html": b"sub", "s.css": b"p{}"})
    client.post("/push/pages/config", content=archive, headers=AUTH)


def test_index_lists_sets(client: TestClient) -> None:
    assert "<ul></ul>" in client.get("/docs/").text
    push(client)
    assert '<a href="config/">config</a>' in client.get("/docs/").text


def test_directories_serve_their_index(client: TestClient) -> None:
    push(client)
    assert client.get("/docs/config/").text == "home"
    assert client.get("/docs/config/sub/").text == "sub"


def test_media_types(client: TestClient) -> None:
    push(client)
    assert client.get("/docs/config/s.css").headers["content-type"].startswith("text/css")


def test_missing_and_unknown(client: TestClient) -> None:
    push(client)
    assert client.get("/docs/config/nope.html").status_code == 404
    assert client.get("/docs/other/index.html").status_code == 404


def test_cannot_leave_the_set(client: TestClient, settings: Settings) -> None:
    push(client)
    (settings.data_dir / "secret.txt").write_text("no")
    assert client.get("/docs/config/%2e%2e/%2e%2e/secret.txt").status_code == 404


def test_unknown_file_type_served_as_bytes(client: TestClient, settings: Settings) -> None:
    push(client)
    (settings.data_dir / "docs" / "config" / "blob.xyzq").write_bytes(b"\x00")
    response = client.get("/docs/config/blob.xyzq")
    assert response.headers["content-type"] == "application/octet-stream"


# Pages uploaded from the menu, into the page's own set.

PAGE = b"<html><head><title> Boiler &amp; pump </title></head><body>hot</body></html>"


def docs_dir(settings: Settings) -> Path:
    return settings.data_dir / "docs"


def test_an_upload_is_stored_under_its_name(settings: Settings, client: TestClient) -> None:
    stored = docs.save_upload(docs_dir(settings), "manual.HTM", "  Boiler   manual ", PAGE)
    assert stored == "boiler-manual.html"
    assert docs.names(docs_dir(settings)) == {"boiler-manual.html": "Boiler manual"}
    assert docs.uploads(docs_dir(settings)) == [
        ("Boiler manual", "/docs/pages/boiler-manual.html", "boiler-manual.html")
    ]
    assert client.get("/docs/pages/boiler-manual.html").content == PAGE
    # The names are the page's own; they are never served.
    assert client.get("/docs/pages/.names.json").status_code == 404
    # The page's own set is not a pushed set in the menu.
    assert docs.pages(docs_dir(settings)) == []


def test_uploads_are_in_name_order(settings: Settings) -> None:
    docs.save_upload(docs_dir(settings), "b.html", "zebra", PAGE)
    docs.save_upload(docs_dir(settings), "a.html", "Apple", PAGE)
    root = docs_dir(settings) / "pages"
    (root / "by-hand.html").write_bytes(PAGE)  # copied in by hand: shown by its title
    (root / "notes.txt").write_text("not a page")
    (root / "sub").mkdir()
    assert [label for label, _, _ in docs.uploads(docs_dir(settings))] == [
        "Apple",
        "Boiler & pump",
        "zebra",
    ]


def test_no_uploads(settings: Settings) -> None:
    assert docs.uploads(docs_dir(settings)) == []
    assert docs.names(docs_dir(settings)) == {}


@pytest.mark.parametrize("text", ["not json", "[1, 2]"])
def test_broken_names_give_titles(settings: Settings, text: str) -> None:
    docs.save_upload(docs_dir(settings), "a.html", "Given", PAGE)
    (docs_dir(settings) / "pages" / ".names.json").write_text(text)
    assert docs.uploads(docs_dir(settings))[0][0] == "Boiler & pump"


def test_names_keep_only_text(settings: Settings) -> None:
    root = docs_dir(settings) / "pages"
    root.mkdir(parents=True)
    (root / ".names.json").write_text(json.dumps({"a.html": "A", "b.html": 3}))
    assert docs.names(docs_dir(settings)) == {"a.html": "A"}


@pytest.mark.parametrize(
    ("filename", "name", "data", "reason"),
    [
        ("page.pdf", "Page", PAGE, "a page is an .html file"),
        ("page.html", " — ", PAGE, "the name needs a letter or a digit"),
        ("page.html", "x" * 101, PAGE, "a name is at most 100 characters"),
        ("page.html", "Page", b"", "the file is empty"),
        ("page.html", "Page", b"x" * (docs.MAX_UPLOAD + 1), "a page is at most 5 MB"),
    ],
)
def test_refused_uploads(
    settings: Settings, filename: str, name: str, data: bytes, reason: str
) -> None:
    with pytest.raises(docs.UploadError, match=reason):
        docs.save_upload(docs_dir(settings), filename, name, data)
    assert not (docs_dir(settings) / "pages").exists()


def test_a_name_taken_is_refused(settings: Settings) -> None:
    docs.save_upload(docs_dir(settings), "a.html", "Boiler manual", PAGE)
    with pytest.raises(docs.UploadError, match=r"boiler-manual\.html is already in pages"):
        docs.save_upload(docs_dir(settings), "b.html", "boiler MANUAL", b"other")
    assert (docs_dir(settings) / "pages" / "boiler-manual.html").read_bytes() == PAGE


def test_removing_an_upload(settings: Settings) -> None:
    docs.save_upload(docs_dir(settings), "a.html", "One", PAGE)
    docs.save_upload(docs_dir(settings), "b.html", "Two", PAGE)
    (docs_dir(settings) / "pages" / "by-hand.html").write_bytes(PAGE)
    docs.remove_upload(docs_dir(settings), "one.html")
    assert docs.names(docs_dir(settings)) == {"two.html": "Two"}
    docs.remove_upload(docs_dir(settings), "by-hand.html")  # no name to drop
    assert [file for _, _, file in docs.uploads(docs_dir(settings))] == ["two.html"]


@pytest.mark.parametrize("filename", ["gone.html", ".names.json", "../x.html", "notes.txt"])
def test_removing_what_is_not_an_upload(settings: Settings, filename: str) -> None:
    root = docs_dir(settings) / "pages"
    root.mkdir(parents=True)
    (root / "notes.txt").write_text("x")
    (root / ".names.json").write_text("{}")
    with pytest.raises(docs.UploadError, match="no page called"):
        docs.remove_upload(docs_dir(settings), filename)
