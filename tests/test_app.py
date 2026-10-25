"""The empty page and the health route."""

import pytest
from fastapi.testclient import TestClient

from jikido import __main__ as entry
from jikido.app import create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_page_renders_empty(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "<title>Jikidō</title>" in response.text


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_no_api_docs(client: TestClient) -> None:
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_main_reads_host_and_port(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: seen.update(kw))
    monkeypatch.setenv("JIKIDO_HOST", "127.0.0.1")
    monkeypatch.setenv("JIKIDO_PORT", "9001")
    entry.main()
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 9001
    assert seen["factory"] is True
