"""The page: header, grid, the bar's item and device lists, `?q=`, partials, icons and the
devices page."""

import html as html_module
import json
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient

from jikido import app as jikido_app
from jikido import lists, messages, views
from jikido.app import PACKAGE_DIR, create_app
from jikido.config import Settings
from jikido.page import PageStore
from jikido.views import greeting
from jikido.watch import Finding, host, service
from jikido.weather import Reading, Weather

PAGE = """\
header:
  name: Ada
  logo: logo.svg
  calendar: https://calendar.example.com/
  timezone: Europe/London
  latitude: 51.5
  longitude: -0.1
links:
  domain: example.net
  search: https://search.example.net/search?q={query}
columns:
  - - group: Work
      items: [box-paperless, vine]
  - - group: Elsewhere
      items: [mqtt]
bookmarks:
  vine: {title: Amazon Vine, url: https://www.example.com/vine}
titles:
  box-paperless: Paperless
icons:
  box-paperless: paperless.svg
  vine: sprout
"""

SERVICES = """\
services:
  box-paperless: {host: box, status: active, name: paperless}
  mqtt: {host: box, status: active}
"""


@pytest.fixture
def dataset(settings: Settings) -> Path:
    data = settings.data_dir
    (data / "inventory").mkdir(parents=True)
    (data / "inventory" / "services.yaml").write_text(SERVICES)
    (data / "page.yaml").write_text(PAGE)
    (data / "messages.txt").write_text("Check the seedlings.\n\n— Garden notebook\n")
    (data / "icons").mkdir()
    (data / "icons" / "logo.svg").write_text("<svg/>")
    (data / "icons" / "paperless.svg").write_text("<svg/>")
    return data


def bar_items(html: str, block: str = "jikido-items") -> list[dict[str, object]]:
    found = re.search(rf'<script type="application/json" id="{block}">(.*?)</script>', html)
    assert found is not None
    items: list[dict[str, object]] = json.loads(found.group(1))
    return items


@pytest.mark.parametrize(
    ("hour", "words"),
    [(4, "night"), (5, "morning"), (12, "afternoon"), (17, "evening"), (22, "night")],
)
def test_greeting(hour: int, words: str) -> None:
    assert greeting(hour) == f"Good {words}"


def test_page(client: TestClient, dataset: Path) -> None:
    html = client.get("/").text
    assert re.search(r"Good \w+, Ada!", html)
    assert '<a href="https://calendar.example.com/">' in html
    assert 'src="/icons/logo.svg"' in html
    assert "Check the seedlings." in html and "Garden notebook" in html
    assert '<a href="https://paperless.example.net" title="box">' in html
    assert '<img class="icon" src="/icons/paperless.svg"' in html
    assert 'class="icon mdi mdi-sprout"' in html
    assert 'class="icon mdi mdi-bookmark-outline"' in html  # mqtt: no icon set
    assert 'class="plain"' in html  # mqtt: in a group, not launchable
    assert 'data-search="https://search.example.net/search?q={query}"' in html
    assert [i["key"] for i in bar_items(html)] == ["box-paperless", "vine"]


def test_empty_dataset_renders(client: TestClient) -> None:
    html = client.get("/").text
    assert re.search(r"Good \w+!</h1>", html)
    assert bar_items(html) == []


def test_every_asset_is_served_here(client: TestClient, dataset: Path) -> None:
    html = client.get("/").text
    assets = re.findall(r'<(?:script|link|img)\b[^>]*?(?:src|href)="([^"]+)"', html)
    assert assets
    for asset in assets:
        assert asset.startswith("/"), asset
        response = client.get(asset)
        assert response.status_code == 200, asset
        if asset.endswith(".css"):
            # Fonts the stylesheets load: woff2 is the format every current browser takes.
            for ref in re.findall(r'url\("?([^")?#]+)', response.text):
                if ref.endswith(".woff2"):
                    font = urljoin(asset, ref)
                    assert client.get(font).status_code == 200, font


def test_messages_off(client: TestClient, dataset: Path) -> None:
    (dataset / "page.yaml").write_text(PAGE.replace("  name: Ada\n", "  messages: false\n"))
    assert "Check the seedlings." not in client.get("/").text


@pytest.mark.parametrize(
    ("query", "location"),
    [
        ("pap", "https://paperless.example.net"),
        ("ama", "https://www.example.com/vine"),
        ("paperless budget", "https://search.example.net/search?q=paperless+budget"),
        ("!sist falcon", "https://search.example.net/search?q=%21sist+falcon"),
    ],
)
def test_query_redirects(client: TestClient, dataset: Path, query: str, location: str) -> None:
    response = client.get("/", params={"q": query}, follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == location


def test_query_without_search_renders_the_page(client: TestClient, dataset: Path) -> None:
    (dataset / "page.yaml").write_text(PAGE.replace("  search:", "  # search:"))
    response = client.get("/", params={"q": "nothing"}, follow_redirects=False)
    assert response.status_code == 200
    assert 'data-query="nothing"' in response.text


def test_partials(client: TestClient, dataset: Path) -> None:
    header = client.get("/partials/header").text
    assert "Ada" in header and "<html" not in header
    grid = client.get("/partials/grid").text
    assert "Amazon Vine" in grid and "<html" not in grid
    assert bar_items(grid)


def test_hand_edit_mistake_keeps_the_page(client: TestClient, dataset: Path) -> None:
    client.get("/")
    (dataset / "page.yaml").write_text(PAGE + "colums: []\n")
    grid = client.get("/partials/grid").text
    assert "Amazon Vine" in grid
    assert "colums: Extra inputs are not permitted" in grid


def test_weather_shown_for_the_configured_place(settings: Settings, dataset: Path) -> None:
    body = {
        "current": {"temperature_2m": 12.6, "weather_code": 3, "is_day": 1},
        "daily": {"temperature_2m_max": [14.0], "temperature_2m_min": [8.4]},
    }
    mock = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    )
    with TestClient(create_app(settings, client=mock)) as client:
        header = client.get("/partials/header").text
        assert "13°C" in header and "14° / 8°" in header
        assert 'title="overcast"' in header and "mdi-weather-cloudy" in header


def test_weather_hidden_after_the_place_changes(client: TestClient, dataset: Path) -> None:
    weather = client.app.state.weather  # type: ignore[attr-defined]  # Starlette types .app as ASGIApp
    weather.current = Reading(10, 11, 9, "fog", "°C", (51.5, -0.1))
    assert "fog" in client.get("/partials/header").text
    weather.current = Reading(10, 11, 9, "fog", "°C", (0.0, 0.0))
    assert "fog" not in client.get("/partials/header").text


def test_icons(client: TestClient, dataset: Path) -> None:
    icons = dataset / "icons"
    (icons / ".hidden.svg").write_text("<svg/>")
    (icons / "notes.txt").write_text("x")
    response = client.get("/icons/logo.svg")
    assert response.status_code == 200
    assert response.headers["content-security-policy"] == "script-src 'none'"
    for name in [".hidden.svg", "notes.txt", "missing.svg"]:
        assert client.get(f"/icons/{name}").status_code == 404
    assert client.get("/icons/..%2Fpage.yaml").status_code == 404


def test_clock_uses_the_page_time_zone(settings: Settings, dataset: Path) -> None:
    store = PageStore(dataset / "page.yaml")
    app = FastAPI()
    app.include_router(
        views.make_router(
            settings,
            store,
            Weather(lambda: store.load()[0].header, httpx.AsyncClient()),
            Jinja2Templates(directory=PACKAGE_DIR / "templates"),
            clock=lambda: datetime(2026, 7, 1, 11, 30, tzinfo=UTC),
        )
    )
    header = TestClient(app).get("/partials/header").text
    assert "Good afternoon, Ada" in header  # 12:30 in London, summer time
    assert "Wednesday, 1 July 2026" in header and "12:30" in header


NOON = datetime(2026, 7, 1, 11, 30, tzinfo=UTC)  # 12:30 in London


def fixed_clock(settings: Settings, dataset: Path) -> TestClient:
    store = PageStore(dataset / "page.yaml")
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")
    templates.env.globals["asset"] = jikido_app.asset
    app = FastAPI()
    app.include_router(
        views.make_router(
            settings,
            store,
            Weather(lambda: store.load()[0].header, httpx.AsyncClient()),
            templates,
            clock=lambda: NOON,
        )
    )
    return TestClient(app)


def message_shown(html: str) -> str:
    found = re.search(r'<blockquote class="message" data-slot="(\d+)">\s*<p>([^<]*)', html)
    assert found is not None
    return found.group(2)


def test_the_arrow_steps_on_in_this_browser_only(settings: Settings, dataset: Path) -> None:
    (dataset / "messages.txt").write_text("a\n---\nb\n---\nc\n— Someone\n")
    before = {p.name: p.read_bytes() for p in dataset.iterdir() if p.is_file()}
    client = fixed_clock(settings, dataset)  # signed out
    slot = str(messages.slot(NOON.astimezone(ZoneInfo("Europe/London")), 1440))
    order = ["a", "b", "c"]
    page = client.get("/").text
    assert f'data-slot="{slot}"' in page and 'aria-label="Next message"' in page
    start = order.index(message_shown(page))
    for skip in range(1, 5):
        stepped = message_shown(client.get(f"/partials/header?skip={skip}&slot={slot}").text)
        assert stepped == order[(start + skip) % 3]
    assert message_shown(client.get(f"/?skip=1&slot={slot}").text) == order[(start + 1) % 3]
    assert message_shown(client.get("/partials/header?skip=1").text) == order[(start + 1) % 3]
    # Steps from an earlier slot, and anything but a whole number, count as 0.
    for query in (f"skip=1&slot={int(slot) - 1}", "skip=-1", "skip=x", "skip=1.5", "skip=²"):
        assert message_shown(client.get(f"/partials/header?{query}").text) == order[start], query
    assert message_shown(client.get(f"/partials/header?skip={'9' * 101}").text) == order[start]
    huge = 3 * 10**99 + 2
    assert message_shown(client.get(f"/partials/header?skip={huge}").text) == order[(start + 2) % 3]
    # The arrow ends the last line: after the attribution, when there is one.
    with_attribution = client.get(f"/partials/header?skip={(2 - start) % 3}&slot={slot}").text
    assert re.search(r"<footer>Someone<button[^>]*class=\"next\"", with_attribution)
    assert {p.name: p.read_bytes() for p in dataset.iterdir() if p.is_file()} == before


def test_no_arrow_for_one_message_or_none(client: TestClient, dataset: Path) -> None:
    assert "Check the seedlings." in client.get("/").text
    assert 'class="next"' not in client.get("/partials/header?skip=3").text
    (dataset / "page.yaml").write_text(PAGE.replace("  name: Ada\n", "  messages: false\n"))
    (dataset / "messages.txt").write_text("a\n---\nb\n")
    header = client.get("/partials/header?skip=1").text
    assert 'class="next"' not in header and "data-slot" not in header


def test_the_light_and_act_now(client: TestClient, dataset: Path) -> None:
    grid = client.get("/partials/grid").text
    assert 'data-key="box-paperless" class="ok"' in grid  # checked at its address
    assert 'data-key="mqtt">' in grid  # no address and no hosts.yaml: nothing watches it
    assert 'data-key="vine">' in grid
    assert "act-now" not in client.get("/partials/side/left").text
    (dataset / "inventory" / "hosts.yaml").write_text("hosts:\n  box: {addresses: [192.0.2.1]}\n")
    assert 'data-key="mqtt" class="ok"' in client.get("/partials/grid").text

    watch = client.app.state.watch  # type: ignore[attr-defined]  # Starlette types .app as ASGIApp
    now = datetime.now(UTC)
    watch.publish("checker", {service("box-paperless"): Finding("fail", "answered 502", now)})
    assert 'data-key="box-paperless" class="fail"' in client.get("/partials/grid").text
    left = client.get("/partials/side/left").text
    london = now.astimezone(ZoneInfo("Europe/London"))
    assert f"answered 502 since {london:%H:%M}" in left and ">on box<" in left
    assert "act-now" in client.get("/").text

    earlier = datetime(2026, 1, 2, 9, 30, tzinfo=UTC)
    watch.publish("checker", {host("box"): Finding("fail", "not answering ping", earlier)})
    assert 'data-key="mqtt" class="fail"' in client.get("/partials/grid").text
    left = client.get("/partials/side/left").text
    assert "not answering ping since 2 Jan 09:30" in left and "2 services on it" in left


def test_widgets_go_where_page_yaml_puts_them(client: TestClient, dataset: Path) -> None:
    watch = client.app.state.watch  # type: ignore[attr-defined]  # Starlette types .app as ASGIApp
    watch.publish("checker", {service("box-paperless"): Finding("fail", "down", datetime.now(UTC))})
    page = dataset / "page.yaml"
    page.write_text(page.read_text() + "widgets:\n  right: [act-now]\n")
    assert "act-now" not in client.get("/partials/side/left").text
    assert "act-now" in client.get("/partials/side/right").text
    whole = client.get("/").text
    assert 'id="side-left"' in whole and 'id="side-right"' in whole
    assert whole.index("act-now") > whole.index('id="side-right"')
    assert client.get("/partials/side/middle").status_code == 422


def test_eyes_follow_widget_keys_through_side_refreshes(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_text("## Today\n- [ ] read\n## Later\n")
    watch = client.app.state.watch  # type: ignore[attr-defined]  # Starlette types .app as ASGIApp
    now = datetime.now(UTC)
    watch.publish(
        "checker",
        {host("one"): Finding("fail", "down", now), host("two"): Finding("warn", "late", now)},
    )
    whole = client.get("/").text
    assert "/static/widgets.js?v=" in whole
    assert whole.count('class="widget-eye"') == 4
    for side, keys in [
        ("left", ["act-now", "maintenance"]),
        ("right", ["list:today", "list:later"]),
    ]:
        part = client.get(f"/partials/side/{side}").text
        assert re.findall(r'class="widget-eye" data-widget="([^"]+)"', part) == keys
        assert part.count('aria-expanded="true"') == len(keys)
    assert "alert-summary" not in whole
    assert f'data-start="{now.isoformat()}"' in whole


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_folds_are_independent_and_changed_alerts_reopen() -> None:
    script = """
    const assert = require("node:assert/strict");
    const vm = require("node:vm");
    const source = require("node:fs").readFileSync(process.argv[1], "utf8");
    const store = new Map();
    const browser = () => {
      const context = {localStorage: {
        getItem: key => store.get(key),
        setItem: (key, value) => store.set(key, value),
        removeItem: key => store.delete(key)
      }};
      vm.runInNewContext(source, context);
      return context;
    };
    const page = browser();
    page.widgetFold("list:projects", "folded");
    assert.equal(browser().widgetFold("list:projects"), "folded");
    assert.ok(!browser().widgetFold("panel:projects"));
    page.widgetFold("list:projects", null);
    assert.ok(!browser().widgetFold("list:projects"));
    const alert = (problem, start) => page.widgetVersion({
      classList: {contains: () => true},
      querySelectorAll: () => [{
        textContent: problem, dataset: {start}, querySelector: () => null,
      }],
    });
    const initial = alert("down", "first");
    assert.equal(initial, alert("down", "first"));
    assert.notEqual(initial, alert("slow", "first"));
    assert.notEqual(initial, alert("down", "second"));
    const names = [{textContent: "Printer"}, {textContent: "Archive"}];
    assert.equal(page.widgetLabel("Today", true, []), "Show Today");
    assert.equal(page.widgetLabel("Today", false, []), "Hide Today");
    assert.equal(page.widgetLabel("Act now", true, names), "Show Act now (Printer, Archive)");
    delete page.localStorage;
    assert.ok(!page.widgetFold("maintenance"));
    page.widgetFold("maintenance", "folded");
    assert.equal(page.widgetFold("maintenance"), "folded");
    assert.ok(!browser().widgetFold("maintenance"));
    """
    subprocess.run(["node", "-e", script, PACKAGE_DIR / "static" / "widgets.js"], check=True)


DEVICES = """\
devices:
  printer: {title: Printer, kind: printer, where: Office, address: 192.0.2.70}
  ap: {title: Hall AP, kind: ap, where: Hall, url: http://192.0.2.5}
  old: {title: Old lamp, kind: bulb, status: replacing}
"""


def test_no_devices_no_devices_link(client: TestClient, dataset: Path) -> None:
    html = client.get("/").text
    assert 'href="/devices"' not in html
    # Lists is not in the menu, and a menu with nothing in it is not shown.
    assert 'class="menu"' not in html and 'href="/lists"' not in html
    assert bar_items(html, "jikido-devices") == []
    assert client.get("/devices").status_code == 404
    (dataset / "inventory" / "devices.yaml").write_text("devices: {}\n")
    assert client.get("/devices").status_code == 404


def test_devices(client: TestClient, dataset: Path) -> None:
    (dataset / "inventory" / "devices.yaml").write_text(DEVICES)
    html = client.get("/").text
    assert '<a href="/devices">Devices</a>' in html
    devices = bar_items(html, "jikido-devices")
    assert [d["key"] for d in devices] == ["ap", "printer"]  # active only, by where
    assert devices[1]["line"] == "printer · Office · 192.0.2.70"
    assert [i["key"] for i in bar_items(html)] == ["box-paperless", "vine"]  # items unchanged

    page = client.get("/devices").text
    assert page.index("Hall AP") < page.index("Printer") < page.index("Old lamp")
    assert '<a href="http://192.0.2.5">Hall AP</a>' in page
    assert '<span class="status">replacing</span>' in page

    to_ap = client.get("/", params={"q": "@hall"}, follow_redirects=False)
    assert to_ap.headers["location"] == "http://192.0.2.5"
    shown = client.get("/", params={"q": "@printer"}, follow_redirects=False)
    assert shown.status_code == 200 and 'data-query="@printer"' in shown.text
    searched = client.get("/", params={"q": "printer"}, follow_redirects=False)
    assert searched.headers["location"] == "https://search.example.net/search?q=printer"


def test_a_stale_devices_file_shows_a_notice(client: TestClient, dataset: Path) -> None:
    (dataset / "inventory" / "devices.yaml").write_text("devices:\n  lamp: {room: Office}\n")
    assert "devices.lamp.room" in client.get("/partials/grid").text
    assert client.get("/devices").status_code == 404


TASKS = """\
Prose that is never shown.

## Today
- [ ] stretch #daily
- [x] call the plumber
- [ ] read <b>this</b>
  a note under it

## Sageframe next
- [x] all done

## Later
- [ ] someday
"""

PASSWORD = "lists-password"


def lists_client(settings: Settings, signed_in: bool = True) -> TestClient:
    editable = Settings(settings.data_dir, settings.push_token, edit_password=PASSWORD)
    client = TestClient(create_app(editable), base_url="https://testserver")
    if signed_in:
        assert client.post("/session", json={"password": PASSWORD}).status_code == 204
    return client


def shown(html: str) -> list[str]:
    """The item texts a widget shows, in order."""
    return re.findall(r'<span class="text">(.*?)</span>', html)


def box(html: str) -> tuple[str, str]:
    """The text box's text and the fingerprint the page sends with it."""
    text = html.split('aria-label="tasks.md"', 1)[1].split(">", 1)[1].split("</textarea>")[0]
    sent = re.search(r'name="fingerprint" value="([^"]*)"', html)
    assert sent is not None
    return text.removeprefix("\n"), sent.group(1)


def test_list_widgets_go_on_the_right(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    right = client.get("/partials/side/right").text
    assert "list:" not in client.get("/partials/side/left").text
    titles = re.findall(r'aria-label="List: ([^"]+)"', right)
    assert titles == ["Today", "Sageframe next", "Later"]
    today = right.split('aria-label="List: Today"')[1].split("</section>")[0]
    assert shown(today) == ["stretch", "read &lt;b&gt;this&lt;/b&gt;"]
    assert today.count("↻") == 1  # stretch is daily
    assert "plumber" not in right and "#daily" not in right and "a note" not in right
    done = right.split('aria-label="List: Sageframe next"')[1].split("</section>")[0]
    assert "<h2>Sageframe next</h2>" in done and "<li" not in done
    assert 'aria-label="List: Later"' in client.get("/").text


def test_list_widgets_placed_by_page_yaml(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    page = dataset / "page.yaml"
    page.write_text(page.read_text() + "widgets:\n  left: [list:later, list:gone]\n")
    left = client.get("/partials/side/left").text
    assert re.findall(r'aria-label="List: ([^"]+)"', left) == ["Later"]
    right = client.get("/partials/side/right").text
    assert re.findall(r'aria-label="List: ([^"]+)"', right) == ["Today", "Sageframe next"]


def test_a_hand_tick_leaves_the_widget(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    assert "stretch" in shown(client.get("/partials/side/right").text)
    (dataset / "tasks.md").write_text(TASKS.replace("- [ ] stretch", "- [x] stretch"))
    assert "stretch" not in shown(client.get("/partials/side/right").text)


def test_an_unreadable_tasks_file_shows_a_notice(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_bytes(b"## Caf\xe9\n- [ ] a\n")
    html = client.get("/").text
    assert "tasks.md: not UTF-8 text" in html.split('id="side-right"')[0]
    assert "List:" not in html
    lists_page = client.get("/lists").text
    assert "not UTF-8" in lists_page and "## Caf\ufffd" in lists_page


def test_lists_page_with_no_file(settings: Settings, dataset: Path) -> None:
    client = lists_client(settings)
    html = client.get("/lists").text
    text, sent = box(html)
    assert html_module.unescape(text) == lists.STARTER and 'type="submit"' in html
    assert "readonly" not in html
    assert not (dataset / "tasks.md").exists()
    assert client.get("/tasks.md").status_code == 404
    response = client.post("/lists", data={"fingerprint": sent, "text": "## Today\r\n- [ ] a\r\n"})
    assert response.status_code == 200 and str(response.url).endswith("/lists?saved=1")
    assert "Saved." in response.text
    assert (dataset / "tasks.md").read_bytes() == b"## Today\n- [ ] a\n"
    assert shown(client.get("/partials/side/right").text) == ["a"]


def test_tasks_md_is_served_as_it_is(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_bytes(TASKS.encode() + b"\r\n")
    response = client.get("/tasks.md")
    assert response.content == TASKS.encode() + b"\r\n"
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"
    (dataset / "tasks.md").unlink()
    (dataset / "tasks.md").mkdir()
    assert client.get("/tasks.md").status_code == 404


def test_lists_page_round_trips_a_leading_blank_line(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text("\n" + TASKS)
    client = lists_client(settings)
    text, sent = box(client.get("/lists").text)
    assert text == "\n" + TASKS.replace("<b>this</b>", "&lt;b&gt;this&lt;/b&gt;")
    client.post("/lists", data={"fingerprint": sent, "text": "\n" + TASKS})
    assert (dataset / "tasks.md").read_text() == "\n" + TASKS


def test_lists_save_refuses_an_unseen_change(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings)
    _, sent = box(client.get("/lists").text)
    by_hand = TASKS.replace("- [ ] read", "- [x] read")
    (dataset / "tasks.md").write_text(by_hand)
    typed = TASKS + "- [ ] typed on the page\n"
    response = client.post("/lists", data={"fingerprint": sent, "text": typed})
    assert response.status_code == 409
    assert "changed since this page read it" in response.text
    text, kept = box(response.text)
    assert "typed on the page" in text and kept == sent
    assert 'href="/lists">Load the current file' in response.text
    assert (dataset / "tasks.md").read_text() == by_hand
    assert client.post("/lists", data={"fingerprint": kept, "text": typed}).status_code == 409


def test_lists_save_needs_the_session(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings, signed_in=False)
    html = client.get("/lists").text
    assert "readonly" in html and 'type="submit"' not in html and "sign in with the pencil" in html
    _, sent = box(html)
    assert client.post("/lists", data={"fingerprint": sent, "text": ""}).status_code == 401
    assert (dataset / "tasks.md").read_text() == TASKS


def test_lists_are_read_only_with_editing_off(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    html = client.get("/lists").text
    assert "readonly" in html and "Read only: editing is off." in html
    text, sent = box(html)
    assert "## Sageframe next" in text
    assert client.post("/lists", data={"fingerprint": sent, "text": ""}).status_code == 403
    assert (dataset / "tasks.md").read_text() == TASKS


def test_lists_save_refusals(settings: Settings, dataset: Path) -> None:
    client = lists_client(settings)
    _, sent = box(client.get("/lists").text)
    big = "x" * (2 * 1024 * 1024)
    response = client.post("/lists", data={"fingerprint": sent, "text": big})
    assert response.status_code == 413 and "at most" in response.text
    (dataset / "tasks.md").mkdir()
    html = client.get("/lists").text
    assert "tasks.md: cannot read:" in html
    response = client.post("/lists", data={"fingerprint": sent, "text": "## Today\n"})
    assert response.status_code == 500 and "tasks.md: cannot save:" in response.text


# The lists on the page: item actions from a widget, behind the session and the fingerprint.

ACTIONS = ["add", "tick", "edit", "delete", "move", "indent", "outdent"]


def widget(html: str, title: str) -> str:
    return html.split(f'aria-label="List: {title}"', 1)[1].split("</section>")[0]


def fingerprint_in(html: str) -> str:
    found = re.search(r'data-fingerprint="([0-9a-f]{64})"', html)
    assert found is not None
    return found.group(1)


def item_action(client: TestClient, action: str, sent: str, **body: object) -> httpx.Response:
    response: httpx.Response = client.post(
        f"/lists/item/{action}", json={"fingerprint": sent, **body}
    )
    return response


def test_signed_out_a_widget_reads_only(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings, signed_in=False)
    right = client.get("/partials/side/right").text
    assert "data-editable" not in right and "data-fingerprint" not in right
    assert "list-add" not in right and "data-raw" not in right and 'role="checkbox"' not in right
    # Each square asks for the password instead.
    assert right.count("data-sign-in") == 3 and 'class="widget list sign-in"' in right
    assert "lists.js" in client.get("/").text
    for action in ACTIONS:
        response = client.post(f"/lists/item/{action}", content=b"not json")
        assert response.status_code == 401, action
    assert (dataset / "tasks.md").read_text() == TASKS


def test_with_editing_off_every_item_route_answers_403(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    right = client.get("/partials/side/right").text
    assert 'class="tick"' not in right and "sign-in" not in right  # plain squares
    for action in ACTIONS:
        assert client.post(f"/lists/item/{action}", json={}).status_code == 403, action


def test_signed_in_a_widget_offers_its_actions(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings)
    today = widget(client.get("/").text, "Today")
    assert 'data-key="today"' in today and "data-editable" in today
    assert fingerprint_in(today) == lists.fingerprint(TASKS.encode())
    assert today.count('class="tick"') == 2 and 'class="list-add"' in today
    assert 'data-raw="stretch #daily"' in today


def test_a_task_added_on_a_widget_is_in_tasks_md(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings)
    sent = fingerprint_in(client.get("/partials/side/right").text)
    response = item_action(client, "add", sent, key="later", text="buy bread #daily")
    assert response.status_code == 200 and "X-Jikido-Refused" not in response.headers
    assert (dataset / "tasks.md").read_text() == TASKS + "- [ ] buy bread #daily\n"
    later = widget(response.text, "Later")
    assert shown(later) == ["someday", "buy bread"] and "↻" in later
    assert fingerprint_in(response.text) == lists.fingerprint((dataset / "tasks.md").read_bytes())


def test_each_action_from_a_widget(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text("## Today\n- [ ] a\n- [ ] b\n  - [ ] b1\n- [ ] c\n")
    client = lists_client(settings)
    path = dataset / "tasks.md"

    def act(action: str, **body: object) -> httpx.Response:
        response = item_action(client, action, lists.fingerprint(path.read_bytes()), **body)
        assert response.status_code == 200, response.text
        return response

    act("add", key="today", text="c1", under=True)
    assert path.read_text() == "## Today\n- [ ] a\n- [ ] b\n  - [ ] b1\n- [ ] c\n  - [ ] c1\n"
    act("delete", key="today", pos=2, sub=0)
    act("tick", key="today", pos=1, sub=0)
    assert path.read_text() == "## Today\n- [ ] a\n- [ ] b\n  - [x] b1\n- [ ] c\n"
    act("tick", key="today", pos=1, sub=0, done=False)  # the undo
    act("edit", key="today", pos=0, text="A")
    act("move", key="today", pos=2, to=0)
    assert path.read_text() == "## Today\n- [ ] c\n- [ ] A\n- [ ] b\n  - [ ] b1\n"
    response = act("indent", key="today", pos=1, text="A!")
    assert response.headers["X-Jikido-Item"] == "0:0"
    assert path.read_text() == "## Today\n- [ ] c\n  - [ ] A!\n- [ ] b\n  - [ ] b1\n"
    sub = widget(response.text, "Today").split('class="subs"')[1]
    assert '<span class="text">A!</span>' in sub
    response = act("outdent", key="today", pos=0, sub=0)
    assert response.headers["X-Jikido-Item"] == "1"
    act("delete", key="today", pos=2)
    assert path.read_text() == "## Today\n- [ ] c\n- [ ] A!\n"


def test_an_action_after_an_unseen_change_is_refused(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings)
    sent = fingerprint_in(client.get("/partials/side/right").text)
    by_hand = TASKS.replace("- [ ] read <b>this</b>", "- [ ] read by hand")
    (dataset / "tasks.md").write_text(by_hand)
    response = item_action(client, "tick", sent, key="today", pos=0)
    assert response.status_code == 409 and response.headers["X-Jikido-Refused"] == "1"
    assert (dataset / "tasks.md").read_text() == by_hand
    today = widget(response.text, "Today")
    assert lists.STALE_ITEM in today and "read by hand" in shown(today)
    assert lists.STALE_ITEM not in widget(response.text, "Later")
    assert fingerprint_in(today) == lists.fingerprint(by_hand.encode())


def test_a_bad_action_is_refused_in_its_widget(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings)
    sent = lists.fingerprint(TASKS.encode())
    response = item_action(client, "outdent", sent, key="today", pos=0)
    assert response.status_code == 400 and "already at the top level" in response.text
    response = item_action(client, "edit", sent, key="today", pos=9, text="x")
    assert response.status_code == 400 and "no such item" in response.text
    assert item_action(client, "rename", sent, key="today").status_code == 404
    assert client.post("/lists/item/tick", json={"key": "today"}).status_code == 422
    assert (dataset / "tasks.md").read_text() == TASKS


def test_an_action_answers_with_its_own_side(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    page = dataset / "page.yaml"
    page.write_text(page.read_text() + "widgets:\n  left: [list:later]\n")
    client = lists_client(settings)
    sent = lists.fingerprint(TASKS.encode())
    response = item_action(client, "tick", sent, key="later", pos=0, side="left")
    assert re.findall(r'aria-label="List: ([^"]+)"', response.text) == ["Later"]


def test_a_sub_item_written_by_hand_shows_under_its_item(client: TestClient, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(
        "## Today\n- [ ] paint\n  - [ ] buy brushes\n  - [x] tape\n  - [ ] sand #daily\n"
        "- [x] done\n  - [ ] hidden with it\n"
    )
    today = widget(client.get("/partials/side/right").text, "Today")
    top, subs = today.split('<ul class="subs">')
    assert shown(top) == ["paint"]
    assert shown(subs) == ["buy brushes", "sand"] and "↻" in subs
    assert "hidden with it" not in today


def tools(html: str) -> str:
    found = re.search(r'<div class="list-tools".*?</div>', html, re.S)
    return found.group(0) if found else ""


def test_the_lists_icons_sit_below_the_lists(settings: Settings, dataset: Path) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    client = lists_client(settings)
    right = client.get("/partials/side/right").text
    assert right.count('class="list-tools"') == 1
    assert right.index('aria-label="List: Later"') < right.index('class="list-tools"')
    assert 'href="/lists"' in tools(right) and "list-new" in tools(right)
    assert fingerprint_in(tools(right)) == lists.fingerprint(TASKS.encode())
    assert "list-tools" not in client.get("/partials/side/left").text
    # Every list on the left: the icons follow them there.
    page = dataset / "page.yaml"
    page.write_text(
        page.read_text() + "widgets:\n  left: [list:today, list:sageframe-next, list:later]\n"
    )
    left = client.get("/partials/side/left").text
    assert left.index('aria-label="List: Later"') < left.index('class="list-tools"')
    assert "list-tools" not in client.get("/partials/side/right").text
    # Signed out, no icons.
    signed_out = lists_client(settings, signed_in=False)
    assert "list-tools" not in signed_out.get("/partials/side/left").text


def test_with_no_lists_the_right_column_holds_only_the_icons(
    settings: Settings, dataset: Path
) -> None:
    client = lists_client(settings)
    right = client.get("/partials/side/right").text
    assert right.strip() == tools(right) and "widget" not in right


def test_a_new_list_from_the_page(settings: Settings, dataset: Path) -> None:
    client = lists_client(settings)
    path = dataset / "tasks.md"
    response = item_action(client, "new-list", lists.fingerprint(b""), key="", text="Groceries")
    assert response.status_code == 200 and response.headers["X-Jikido-Item"] == "groceries"
    assert path.read_text() == lists.FORMAT + "\n## Groceries\n"
    assert 'aria-label="List: Groceries"' in response.text
    sent = lists.fingerprint(path.read_bytes())
    item_action(client, "new-list", sent, key="", text="## Hardware")
    assert path.read_text().endswith("## Groceries\n\n## Hardware\n")
    response = item_action(client, "new-list", sent, key="", text="Late")
    assert response.status_code == 409 and lists.STALE_ITEM in tools(response.text)


def test_the_add_field_offers_its_level_when_an_item_shows(
    settings: Settings, dataset: Path
) -> None:
    (dataset / "tasks.md").write_text(TASKS)
    right = lists_client(settings).get("/partials/side/right").text
    assert 'class="add-level"' in widget(right, "Today")
    assert 'class="add-level"' not in widget(right, "Sageframe next")  # nothing showing
