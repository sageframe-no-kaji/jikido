"""The page: header, grid, the bar's item and device lists, `?q=`, partials, icons and the
devices page."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
from fastapi.testclient import TestClient

from jikido import views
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


DEVICES = """\
devices:
  printer: {title: Printer, kind: printer, where: Office, address: 192.0.2.70}
  ap: {title: Hall AP, kind: ap, where: Hall, url: http://192.0.2.5}
  old: {title: Old lamp, kind: bulb, status: replacing}
"""


def test_no_devices_no_menu(client: TestClient, dataset: Path) -> None:
    html = client.get("/").text
    assert 'href="/devices"' not in html and 'class="menu"' not in html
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
