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
    assert 'aria-label="Menu"' in html and 'href="/docs/infra/rack/map.html"' in html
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
    body = {"version": version(editable), "key": "a", "title": "Alpha", "url": "", "note": "ring"}
    editor.post("/edit/edit-item", json=body)
    assert "{title: Alpha," in (editable.data_dir / "page.yaml").read_text()
    assert 'value="ring"' in editor.get("/partials/item?key=a").text
    editor.post("/edit/delete-link", json={"version": version(editable), "key": "a"})
    page = (editable.data_dir / "page.yaml").read_text()
    assert "items: [b]" in page and "Alpha" not in page


def test_settings_dialog_and_saves(editable: Settings, editor: TestClient) -> None:
    html = editor.get("/partials/settings").text
    assert 'name="timezone" value="UTC"' in html and "<textarea" in html
    body = {
        "version": version(editable),
        "name": "Tyro",
        "latitude": 42.4,
        "units": "imperial",
        "message_every": 240,
    }
    assert "X-Jikido-Refused" not in editor.post("/edit/header", json=body).headers
    page = (editable.data_dir / "page.yaml").read_text()
    assert "message_every: 240" in page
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


def test_icon_routes_need_the_session(editable: Settings) -> None:
    client = TestClient(create_app(editable))
    assert client.get("/partials/icons?key=a&q=git").status_code == 401
    upload = client.post("/edit/icon?key=a&name=x.svg", content=b"<svg/>")
    assert upload.status_code == 401
    assert not (editable.data_dir / "icons").exists()


def test_icon_search_set_and_default(editable: Settings, editor: TestClient) -> None:
    html = editor.get("/partials/icons?key=a&q=github").text
    assert 'data-set-icon="github"' in html and "mdi-github" in html
    assert "No icon by that name" in editor.get("/partials/icons?key=a&q=zzzzqq").text
    editor.post("/edit/set-icon", json={"version": version(editable), "key": "a", "icon": "star"})
    assert "icons:\n  a: star" in (editable.data_dir / "page.yaml").read_text()
    dialog = editor.get("/partials/item?key=a").text
    assert "use the one by name" in dialog and "mdi-star" in dialog


def test_upload_then_it_is_found_and_served(editable: Settings, editor: TestClient) -> None:
    response = editor.post("/edit/icon?key=a&name=Beta.svg", content=b"<svg></svg>")
    assert response.headers["X-Jikido-Icon"] == "beta.svg"
    assert 'data-set-icon="beta.svg"' in response.text and '<img class="icon"' in response.text
    served = editor.get("/icons/beta.svg")
    assert served.headers["X-Content-Type-Options"] == "nosniff"
    # b (titled Beta) is named like the icon, so it shows it with no icons: entry
    assert 'src="/icons/beta.svg"' in editor.get("/partials/grid").text
    refused = editor.post("/edit/icon?key=a&name=beta.svg", content=b"<svg></svg>")
    assert refused.headers["X-Jikido-Refused"] == "1" and "already in icons/" in refused.text


# The logo from the settings (ho-02.7): the dataset's own icons, written to header: logo:.

RUNE = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'


def with_icons(settings: Settings, *names: str) -> None:
    folder = settings.data_dir / "icons"
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_bytes(RUNE)


def logo_of(settings: Settings, logo: str) -> dict[str, str]:
    return {"version": version(settings), "logo": logo}


def test_settings_shows_the_logo_row(editable: Settings, editor: TestClient) -> None:
    html = editor.get("/partials/settings").text
    assert "data-logo-row" in html and "data-change-logo" in html
    assert 'class="dialog-note">none<' in html and 'data-set-logo=""' not in html
    with_icons(editable, "rune.svg")
    editor.post("/edit/logo", json=logo_of(editable, "rune.svg"))
    html = editor.get("/partials/settings").text
    assert 'class="logo-preview" src="/icons/rune.svg"' in html and 'data-set-logo=""' in html


def test_the_logo_is_set_shown_and_removed(editable: Settings, editor: TestClient) -> None:
    with_icons(editable, "rune.svg")
    page = editable.data_dir / "page.yaml"
    response = editor.post("/edit/logo", json=logo_of(editable, "rune.svg"))
    assert "X-Jikido-Refused" not in response.headers
    assert 'src="/icons/rune.svg"' in response.text and "data-logo-row" in response.text
    assert page.read_text() == PAGE + "header:\n  logo: rune.svg\n"
    assert '<img class="logo" src="/icons/rune.svg"' in editor.get("/partials/header").text
    # A settings save leaves the logo as it is.
    editor.post("/edit/header", json={"version": version(editable), "name": "Ada"})
    assert "logo: rune.svg" in page.read_text()
    cleared = editor.post("/edit/logo", json=logo_of(editable, ""))
    assert "X-Jikido-Refused" not in cleared.headers and 'class="dialog-note">none<' in cleared.text
    assert "logo" not in page.read_text() and "name: Ada" in page.read_text()
    assert 'class="logo"' not in editor.get("/partials/header").text


def test_the_logo_route_refuses(editable: Settings, editor: TestClient) -> None:
    with_icons(editable, "rune.svg", ".hidden.svg", "notes.txt")
    page = editable.data_dir / "page.yaml"
    outsider = TestClient(create_app(editable))
    assert outsider.post("/edit/logo", json=logo_of(editable, "rune.svg")).status_code == 401
    stale = editor.post("/edit/logo", json={"version": "old", "logo": "rune.svg"})
    assert stale.headers["X-Jikido-Refused"] == "1" and "changed since" in stale.text
    for name in ("missing.svg", "github", ".hidden.svg", "notes.txt", "../page.yaml"):
        refused = editor.post("/edit/logo", json=logo_of(editable, name))
        assert refused.headers["X-Jikido-Refused"] == "1" and "no icon called" in refused.text
    assert page.read_text() == PAGE


def test_the_picker_for_the_logo_shows_only_own_icons(
    editable: Settings, editor: TestClient
) -> None:
    html = editor.get("/partials/icons?logo=1&q=").text
    assert "No icons of your own yet" in html
    with_icons(editable, "github.svg")
    html = editor.get("/partials/icons?logo=1&q=git").text
    assert 'data-set-logo="github.svg"' in html and "mdi-github" not in html
    assert "data-set-icon" not in html
    assert "No icon of yours by that name" in editor.get("/partials/icons?logo=1&q=zzq").text
    outsider = TestClient(create_app(editable))
    assert outsider.get("/partials/icons?logo=1&q=").status_code == 401


def test_an_upload_for_the_logo(editable: Settings, editor: TestClient) -> None:
    response = editor.post("/edit/icon?logo=1&name=Rune.svg", content=RUNE)
    assert response.headers["X-Jikido-Icon"] == "rune.svg"
    assert 'data-set-logo="rune.svg"' in response.text
    editor.post("/edit/logo", json=logo_of(editable, "rune.svg"))
    assert "logo: rune.svg" in (editable.data_dir / "page.yaml").read_text()
    refused = editor.post("/edit/icon?logo=1&name=x.txt", content=b"hi")
    assert refused.headers["X-Jikido-Refused"] == "1" and "data-set-icon" not in refused.text


def test_new_services_pane_count_place_and_dismiss(stocked: Settings, editor: TestClient) -> None:
    with (stocked.data_dir / "page.yaml").open("a") as page:
        page.write("links: {domain: example.net}\n")
    assert '<span class="count">1</span>' in editor.get("/").text
    grid = editor.get("/partials/grid?edit=1").text
    assert 'data-place="box-notes"' in grid and 'data-new-count="1"' in grid
    assert '<option value="1:0">Play</option>' in grid
    assert 'class="new-pane"' not in editor.get("/partials/grid").text  # edit mode only
    editor.post("/edit/dismiss", json={"version": version(stocked), "key": "box-notes"})
    assert "dismissed: [box-notes]" in (stocked.data_dir / "page.yaml").read_text()
    assert 'class="new-pane"' not in editor.get("/partials/grid?edit=1").text
    assert 'class="count"' not in editor.get("/").text


# Pages from the menu: uploaded and removed in edit mode, behind the session.

UPLOAD = b"<html><head><title>Boiler</title></head><body>hot</body></html>"


def menu_of(html: str) -> str:
    return html[html.index('<details class="menu') : html.index("</details>")]


def test_an_editable_page_always_draws_the_menu(editable: Settings) -> None:
    # Nothing to list: the menu is drawn, marked empty, so edit mode can show it for its +.
    html = TestClient(create_app(editable)).get("/").text
    menu = menu_of(html)
    assert 'class="menu empty"' in menu and "data-upload-page" in menu
    assert "open" not in menu.split(">", 1)[0]


def test_uploading_and_removing_a_page(editor: TestClient, editable: Settings) -> None:
    response = editor.post("/edit/page?file=boiler.html&name=Boiler+room", content=UPLOAD)
    assert response.status_code == 200 and "X-Jikido-Refused" not in response.headers
    # The menu comes back open and not empty: the page by its given name, with a remove button.
    assert '<details class="menu" open>' in response.text
    assert '<a href="/docs/pages/boiler-room.html">Boiler room</a>' in response.text
    assert 'data-remove-page="boiler-room.html"' in response.text
    assert editor.get("/docs/pages/boiler-room.html").content == UPLOAD
    menu = menu_of(editor.get("/").text)
    assert '<p class="menu-set">pages</p>' in menu and 'class="menu empty"' not in menu

    response = editor.delete("/edit/page/boiler-room.html")
    assert response.status_code == 200 and "X-Jikido-Refused" not in response.headers
    assert "boiler-room" not in response.text and 'class="menu empty" open' in response.text
    assert editor.get("/docs/pages/boiler-room.html").status_code == 404


def test_uploads_come_after_the_pushed_sets(editor: TestClient, editable: Settings) -> None:
    root = editable.data_dir / "docs" / "zebra"
    root.mkdir(parents=True)
    (root / "index.html").write_text("<title>Zebra</title>")
    editor.post("/edit/page?file=a.html&name=Alpha", content=UPLOAD)
    menu = menu_of(editor.get("/").text)
    assert menu.index(">zebra<") < menu.index(">pages<") < menu.index("data-upload-page")
    # Pushed pages carry no remove button.
    assert menu.count("data-remove-page") == 1


def test_refused_page_writes_show_in_the_menu(editor: TestClient) -> None:
    editor.post("/edit/page?file=a.html&name=Boiler", content=UPLOAD)
    response = editor.post("/edit/page?file=b.html&name=boiler", content=b"other")
    assert response.headers["X-Jikido-Refused"] == "1"
    assert '<p class="notice">a page called boiler.html is already in pages</p>' in response.text
    response = editor.delete("/edit/page/nothing.html")
    assert response.headers["X-Jikido-Refused"] == "1"
    assert "no page called nothing.html in pages" in response.text


def test_page_writes_need_the_session(editable: Settings) -> None:
    client = TestClient(create_app(editable))
    assert client.post("/edit/page?file=a.html&name=A", content=UPLOAD).status_code == 401
    assert client.delete("/edit/page/a.html").status_code == 401
    assert not (editable.data_dir / "docs").exists()


def test_without_editing_an_empty_menu_is_not_drawn(client: TestClient) -> None:
    assert '<details class="menu' not in client.get("/").text


def camera_config() -> dict[str, object]:
    return {
        "relay": "https://relay.example.org:8443/video/",
        "feeds": [
            {"name": "Garden & pond", "stream": "pond-1"},
            {"name": 'Gate "A" <south>', "stream": "gate 2"},
        ],
    }


def test_cameras_settings_lifecycle(editable: Settings, editor: TestClient) -> None:
    path = editable.data_dir / "page.yaml"
    viewer = TestClient(create_app(editable))
    assert viewer.get("/cameras").status_code == 404
    assert 'href="/cameras"' not in viewer.get("/").text
    body = {"version": version(editable), "timezone": "UTC", "cameras": camera_config()}
    assert viewer.post("/edit/header", json=body).status_code == 401
    assert path.read_text() == PAGE
    assert "X-Jikido-Refused" not in editor.post("/edit/header", json=body).headers
    saved = path.read_text()
    assert "# hand comment" in saved
    assert "X-Jikido-Refused" in editor.post("/edit/header", json=body).headers
    assert path.read_text() == saved
    dialog = editor.get("/partials/settings").text
    assert 'value="https://relay.example.org:8443/video"' in dialog
    assert 'value="gate 2"' in dialog
    assert "Garden &amp; pond" in dialog
    assert viewer.get("/partials/settings").status_code == 401
    grid = viewer.get("/partials/grid").text
    assert grid.count('href="/cameras"') == 1
    assert grid.index('href="/cameras"') < grid.index("Alpha")
    assert 'href="/cameras"' not in editor.get("/partials/grid?edit=1").text
    home = viewer.get("/").text
    assert "relay.example.org" not in home and home.count('href="/cameras"') == 2
    assert viewer.get("/?q=cameras", follow_redirects=False).headers["location"] == "/cameras"
    player = viewer.get("/cameras")
    assert player.headers["cache-control"] == "no-store"
    assert player.text.count('class="feed"') == 2
    assert 'data-stream="gate 2"' in player.text and "&lt;south&gt;" in player.text
    assert 'data-relay="https://relay.example.org:8443/video"' in player.text

    # Older clients omit the field. Their header edits must preserve all feeds.
    editor.post("/edit/header", json={"version": version(editable), "name": "Ada"})
    assert TestClient(create_app(editable)).get("/cameras").text == player.text
    changed = {"relay": "http://relay.example.org", "feeds": [{"name": "Deck", "stream": "d"}]}
    editor.post("/edit/header", json={**body, "version": version(editable), "cameras": changed})
    assert "Deck" in viewer.get("/cameras").text and "pond" not in viewer.get("/cameras").text
    path.write_text("cameras: invalid")
    assert "Deck" in viewer.get("/cameras").text
    path.write_text(saved)
    editor.post("/edit/header", json={**body, "version": version(editable), "cameras": None})
    assert viewer.get("/cameras").status_code == 404
    assert "cameras:" not in path.read_text() and 'href="/cameras"' not in viewer.get("/").text


@pytest.mark.parametrize(
    "invalid",
    [
        {"relay": "javascript:alert(1)"},
        {"relay": "https://user@relay.example.org"},
        {"relay": "https://relay.example.org?query"},
        {"relay": "https://relay.example.org:bad"},
        {"feeds": []},
        {"feeds": [{"stream": "  ", "name": "Window"}]},
        {"feeds": [{"stream": "one", "name": " "}]},
        {"feeds": [{"stream": "rtsp://relay.example.org/path", "name": "Window"}]},
        {"feeds": [{"stream": "one", "name": "Window"}, {"stream": " one ", "name": "Yard"}]},
        {"unknown": True},
    ],
)
def test_cameras_refuse_invalid_settings(
    editable: Settings, editor: TestClient, invalid: dict[str, object]
) -> None:
    body = {"version": version(editable), "cameras": camera_config() | invalid}
    assert editor.post("/edit/header", json=body).status_code == 422
    assert (editable.data_dir / "page.yaml").read_text() == PAGE
