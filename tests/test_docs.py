"""Serving pushed page sets read-only under /docs/."""

from fastapi.testclient import TestClient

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
