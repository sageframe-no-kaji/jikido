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


SERVICES = """\
services:
  box-notes: {name: notes, host: box, launcher: true, status: active}
"""


@pytest.fixture
def stocked(editable: Settings) -> Settings:
    inventory = editable.data_dir / "inventory"
    inventory.mkdir()
    (inventory / "services.yaml").write_text(SERVICES)
    return editable


def test_partials_and_new_writes_need_the_session(editable: Settings) -> None:
    client = TestClient(create_app(editable))
    for url in ["/partials/picker?col=0&index=0", "/partials/item?key=a", "/partials/settings"]:
        assert client.get(url).status_code == 401
    body = {"version": version(editable), "key": "a", "col": 1, "index": 0}
    assert client.post("/edit/add-item", json=body).status_code == 401
    header = {"version": version(editable), "name": "X"}
    assert client.post("/edit/header", json=header).status_code == 401
    assert (
        client.post("/edit/messages", json={"messages_version": "", "text": "x"}).status_code == 401
    )
    assert (editable.data_dir / "page.yaml").read_text() == PAGE


def test_picker_lists_what_the_group_lacks(stocked: Settings) -> None:
    client = TestClient(create_app(stocked), base_url="https://testserver")
    client.post("/session", json={"password": PASSWORD})
    html = client.get("/partials/picker?col=1&index=0").text
    assert "Add to Play" in html
    assert 'data-pick="a"' in html and 'data-pick="box-notes"' in html
    assert '<span class="where">Work</span>' in html
    assert 'data-pick="a"' not in client.get("/partials/picker?col=0&index=0").text
    assert client.get("/partials/picker?col=4&index=0").status_code == 404


def test_add_item_and_add_link_through_the_routes(stocked: Settings, editor: TestClient) -> None:
    body = {"version": version(stocked), "key": "box-notes", "col": 1, "index": 0}
    response = editor.post("/edit/add-item", json=body)
    assert "X-Jikido-Refused" not in response.headers
    body = {"version": version(stocked), "title": "Notes", "url": "n.example.net", "col": 1}
    editor.post("/edit/add-link", json=body)
    page = (stocked.data_dir / "page.yaml").read_text()
    assert "items: [box-notes, notes]" in page and "# hand comment" in page
    refused = editor.post("/edit/add-item", json={"version": "old", "key": "a", "col": 1})
    assert refused.headers["X-Jikido-Refused"] == "1"
    assert refused.text.index("changed since") < refused.text.index('class="grid edit"')


def test_item_dialog_by_kind(stocked: Settings, editor: TestClient) -> None:
    bookmark = editor.get("/partials/item?key=a").text
    assert 'name="url"' in bookmark and "delete link" in bookmark
    service = editor.get("/partials/item?key=box-notes").text
    assert 'name="url"' not in service and "on box" in service and 'placeholder="notes"' in service
    assert "not in the inventory" in editor.get("/partials/item?key=ghost").text
    page = stocked.data_dir / "page.yaml"
    page.write_text(PAGE + "services:\n  p: {title: Printer, url: https://p.example.net}\n")
    assert 'value="https://p.example.net"' in editor.get("/partials/item?key=p").text


def test_edit_and_delete_through_the_routes(editable: Settings, editor: TestClient) -> None:
    body = {"version": version(editable), "key": "a", "title": "Alpha", "url": ""}
    editor.post("/edit/edit-item", json=body)
    assert "{title: Alpha," in (editable.data_dir / "page.yaml").read_text()
    editor.post("/edit/delete-link", json={"version": version(editable), "key": "a"})
    page = (editable.data_dir / "page.yaml").read_text()
    assert "items: [b]" in page and "Alpha" not in page


def test_settings_dialog_and_saves(editable: Settings, editor: TestClient) -> None:
    html = editor.get("/partials/settings").text
    assert 'name="timezone" value="UTC"' in html and "<textarea" in html
    body = {"version": version(editable), "name": "Tyro", "latitude": 42.4, "units": "imperial"}
    assert "X-Jikido-Refused" not in editor.post("/edit/header", json=body).headers
    page = (editable.data_dir / "page.yaml").read_text()
    assert "name: Tyro" in page and "latitude: 42.4" in page and "# hand comment" in page
    assert "Good" in editor.get("/partials/header").text and "Tyro" in editor.get("/").text

    sent = html.split('name="messages_version" value="')[1].split('"')[0]
    saved = editor.post("/edit/messages", json={"messages_version": sent, "text": "Be here.\r\n"})
    assert "X-Jikido-Refused" not in saved.headers
    assert (editable.data_dir / "messages.txt").read_text() == "Be here.\n"
    again = editor.post("/edit/messages", json={"messages_version": sent, "text": "Other"})
    assert again.headers["X-Jikido-Refused"] == "1"
    assert (editable.data_dir / "messages.txt").read_text() == "Be here.\n"


def test_assets_carry_their_hash(client: TestClient) -> None:
    html = client.get("/").text
    assert "/static/page.css?v=" in html and "/static/bar.js?v=" in html
    url = html.split('href="/static/page.css?v=')[1].split('"')[0]
    assert len(url) == 12 and client.get("/static/page.css?v=" + url).status_code == 200
