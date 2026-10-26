"""Edit routes: the session, page writes through the grid, and the infra pages menu."""

import pytest
from fastapi.testclient import TestClient

from jikido import pagefile, session
from jikido.app import create_app
from jikido.config import Settings
from jikido.docs import pages

PASSWORD = "open sesame"
PAGE = """\
# hand comment
columns:
- - group: Work
    items: [a, b]
- - group: Play
    items: []
bookmarks:
  a: {title: Alpha, url: https://a.example.net}
  b: {title: Beta, url: https://b.example.net}
"""


@pytest.fixture
def editable(settings: Settings) -> Settings:
    settings.data_dir.mkdir(parents=True)
    (settings.data_dir / "page.yaml").write_text(PAGE)
    return Settings(settings.data_dir, settings.push_token, edit_password=PASSWORD)


@pytest.fixture
def editor(editable: Settings) -> TestClient:
    client = TestClient(create_app(editable), base_url="https://testserver")
    assert client.post("/session", json={"password": PASSWORD}).status_code == 204
    return client


def version(settings: Settings) -> str:
    return pagefile.current_version(settings.data_dir / "page.yaml")


def test_signing_in_sets_a_strict_cookie(editable: Settings) -> None:
    client = TestClient(create_app(editable), base_url="https://testserver")
    response = client.post("/session", json={"password": PASSWORD})
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" in cookie
    assert "jikido_session=" + session.token(PASSWORD) in cookie


def test_wrong_password(editable: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jikido.views.WRONG_PASSWORD_DELAY", 0)
    client = TestClient(create_app(editable))
    assert client.post("/session", json={"password": "nope"}).status_code == 401


def test_password_check_without_a_password(settings: Settings) -> None:
    assert not session.password_matches(settings, "anything")


def test_no_password_means_no_editing(client: TestClient) -> None:
    assert client.post("/session", json={"password": "x"}).status_code == 503
    assert 'x-data="editMode"' not in client.get("/").text
    assert client.post("/edit/add-group", json={"version": "", "title": "X"}).status_code == 401


def test_writes_need_the_session(editable: Settings) -> None:
    client = TestClient(create_app(editable))
    body = {"version": version(editable), "title": "X"}
    assert client.post("/edit/add-group", json=body).status_code == 401
    client.cookies.set(session.COOKIE, "forged")
    assert client.post("/edit/add-group", json=body).status_code == 401
    assert (editable.data_dir / "page.yaml").read_text() == PAGE
    assert client.get("/").status_code == 200


def test_edit_grid_only_for_the_session(editable: Settings, editor: TestClient) -> None:
    assert 'class="grid edit"' in editor.get("/partials/grid?edit=1").text
    outsider = TestClient(create_app(editable))
    assert 'class="grid edit"' not in outsider.get("/partials/grid?edit=1").text
    assert 'data-signed-in="true"' in editor.get("/").text
    assert 'data-signed-in="false"' in outsider.get("/").text


def test_move_item_through_the_route(editable: Settings, editor: TestClient) -> None:
    body = {
        "version": version(editable),
        "key": "a",
        "from_col": 0,
        "from_index": 0,
        "from_pos": 0,
        "to_col": 1,
        "to_index": 0,
        "to_pos": 0,
    }
    grid = editor.post("/edit/move-item", json=body).text
    assert 'class="grid edit"' in grid
    text = (editable.data_dir / "page.yaml").read_text()
    assert "# hand comment" in text and "items: [a]" in text and "items: [b]" in text
    assert f'data-version="{version(editable)}"' in grid


def test_stale_and_invalid_edits_say_so(editable: Settings, editor: TestClient) -> None:
    stale = editor.post("/edit/add-group", json={"version": "old", "title": "X"}).text
    assert "changed since the page read it" in stale
    bad = editor.post("/edit/add-group", json={"version": version(editable), "title": " "}).text
    assert "1 to 60" in bad
    assert (editable.data_dir / "page.yaml").read_text() == PAGE
    assert editor.post("/edit/explode", json={"version": ""}).status_code == 404


def test_sign_out(editor: TestClient) -> None:
    response = editor.delete("/session")
    assert response.status_code == 204
    assert 'jikido_session=""' in response.headers["set-cookie"]


def test_infra_pages(settings: Settings, client: TestClient) -> None:
    root = settings.data_dir / "docs" / "infra"
    (root / "rack").mkdir(parents=True)
    (root / "index.html").write_text("<html><head><title> Inventory &amp; more </title>")
    (root / "rack" / "map.html").write_text("<p>no title</p>")
    (root / "style.css").write_text("body{}")
    (root / "odd.html").mkdir()  # a directory named like a page is skipped
    (settings.data_dir / "docs" / "empty").mkdir()
    assert pages(settings.data_dir / "docs") == [
        (
            "infra",
            [("Inventory & more", "/docs/infra/index.html"), ("map", "/docs/infra/rack/map.html")],
        )
    ]
    html = client.get("/").text
    assert 'aria-label="Infra pages"' in html and 'href="/docs/infra/rack/map.html"' in html
    assert pages(settings.data_dir / "nothing") == []
