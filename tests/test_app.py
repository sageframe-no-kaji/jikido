"""The page, the health route, settings and the entry point."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jikido import __main__ as entry
from jikido.app import create_app
from jikido.config import Settings


def test_page_renders_empty(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "<title>Jikidō</title>" in response.text


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_no_api_docs(client: TestClient) -> None:
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/redoc").status_code == 404


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("JIKIDO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("JIKIDO_PUSH_TOKEN", "")
    monkeypatch.setenv("JIKIDO_EDIT_PASSWORD", "")
    settings = Settings.from_env()
    assert settings.data_dir == tmp_path
    assert settings.push_token is None
    assert settings.edit_password is None


def test_create_app_reads_env_by_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("JIKIDO_DATA_DIR", str(tmp_path))
    assert TestClient(create_app()).get("/health").status_code == 200


def test_main_reads_host_and_port(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: seen.update(kw))
    monkeypatch.setenv("JIKIDO_HOST", "127.0.0.1")
    monkeypatch.setenv("JIKIDO_PORT", "9001")
    entry.main()
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 9001
    assert seen["factory"] is True


def test_start_runs_a_reset_missed_while_down(settings: Settings) -> None:
    data = settings.data_dir
    data.mkdir(parents=True)
    (data / "tasks.md").write_text("## Today\n- [x] stretch #daily\n- [x] done\n- [ ] open\n")
    (data / "lists-reset.json").write_text('{"last": "2000-01-01T04:00:00+00:00"}')
    with TestClient(create_app(settings)):
        assert (data / "tasks.md").read_text() == "## Today\n- [ ] stretch #daily\n- [ ] open\n"
    assert '"2000-' not in (data / "lists-reset.json").read_text()
