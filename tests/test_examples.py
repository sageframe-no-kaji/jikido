"""The example dataset: it stands alone, and with its inventory it validates and renders."""

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jikido import checker, items, lists
from jikido.app import create_app
from jikido.config import Settings
from jikido.inventory import validate
from jikido.page import PageStore
from jikido.watch import Finding, host, service

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def dataset(data_dir: Path, with_inventory: bool) -> TestClient:
    data_dir.mkdir(parents=True)
    shutil.copy(EXAMPLES / "page.yaml", data_dir / "page.yaml")
    if with_inventory:
        shutil.copytree(EXAMPLES / "inventory", data_dir / "inventory")
    return TestClient(create_app(Settings(data_dir=data_dir, push_token=None)))


def notices(html: str) -> list[str]:
    return [part.split("</p>")[0] for part in html.split('<p class="notice">')[1:]]


def targets(data_dir: Path) -> list[checker.Target]:
    page, _ = PageStore(data_dir / "page.yaml").load()
    services, _ = items.load_services(data_dir)
    hosts, _ = items.load_all_hosts(data_dir, page)
    return checker.targets(page, services, hosts)


def test_the_page_alone_pings_its_hosts(settings: Settings) -> None:
    client = dataset(settings.data_dir, with_inventory=False)
    assert notices(client.get("/").text) == []
    assert checker.Target(host("attic"), addresses=("192.0.2.10", "198.51.100.10")) in targets(
        settings.data_dir
    )

    watch = client.app.state.watch  # type: ignore[attr-defined]  # Starlette types .app as ASGIApp
    down = datetime(2026, 1, 2, 9, 30, tzinfo=UTC)
    watch.publish("checker", {host("attic"): Finding("fail", "not answering ping", down)})
    grid = client.get("/partials/grid").text
    assert 'data-key="photos" class="fail"' in grid and 'data-key="notes" class="fail"' in grid
    assert 'data-key="printer">' in grid  # check: false, so no dot
    left = client.get("/partials/side/left").text
    assert left.count("</li>") == 1
    assert f'data-start="{down.isoformat()}"' in left
    assert "not answering ping since 2 Jan 09:30" in left and "2 services on it" in left


def test_the_inventory_validates() -> None:
    for path in sorted((EXAMPLES / "inventory").glob("*.yaml")):
        validate(path.stem, path.read_text(encoding="utf-8"))
    assert sorted(p.stem for p in (EXAMPLES / "inventory").glob("*.yaml")) == [
        "devices",
        "hosts",
        "services",
    ]


def test_with_the_inventory_it_renders(settings: Settings) -> None:
    client = dataset(settings.data_dir, with_inventory=True)
    page = client.get("/")
    assert page.status_code == 200 and notices(page.text) == []
    subjects = {target.subject for target in targets(settings.data_dir)}
    assert subjects == {
        service("photos"),
        service("notes"),
        service("wiki"),
        service("music"),
        host("attic"),
        host("cellar"),
    }

    watch = client.app.state.watch  # type: ignore[attr-defined]  # Starlette types .app as ASGIApp
    watch.publish("checker", {host("attic"): Finding("fail", "down", datetime.now(UTC))})
    left = client.get("/partials/side/left").text
    assert "3 services on it" in left  # an inventory service on a page-declared host collapses too


def test_the_devices_page_and_the_bar(settings: Settings) -> None:
    alone = dataset(settings.data_dir / "alone", with_inventory=False)
    assert alone.get("/devices").status_code == 404
    assert 'href="/devices"' not in alone.get("/").text

    client = dataset(settings.data_dir / "full", with_inventory=True)
    page = client.get("/devices").text
    rows = page.split("<tbody>")[1].split("<tr")[1:]
    # by where: garage, hallway, kitchen
    assert ["Garage sensor" in rows[0], "Hall access point" in rows[1]] == [True, True]
    assert "Kitchen Bulb" in rows[2] and 'class="status">replacing<' in rows[2]
    assert '<a href="http://192.0.2.60">Hall access point</a>' in page
    assert 'href="/devices"' in client.get("/").text
    found = client.get("/", params={"q": "@hall"}, follow_redirects=False)
    assert found.status_code == 302 and found.headers["location"] == "http://192.0.2.60"
    garage = client.get("/", params={"q": "@garage"}, follow_redirects=False)
    assert garage.status_code == 200 and 'data-query="@garage"' in garage.text


@pytest.mark.parametrize("name", ["page.yaml", "inventory/hosts.yaml", "inventory/devices.yaml"])
def test_examples_use_documentation_addresses(name: str) -> None:
    text = (EXAMPLES / name).read_text(encoding="utf-8")
    for line in text.splitlines():
        for word in line.replace(",", " ").replace("[", " ").replace("]", " ").split():
            if word.count(".") == 3 and word.replace(".", "").isdigit():
                assert word.startswith(("192.0.2.", "198.51.100.", "203.0.113.")), word


def test_the_example_lists(settings: Settings) -> None:
    client = dataset(settings.data_dir, with_inventory=False)
    shutil.copy(EXAMPLES / "tasks.md", settings.data_dir / "tasks.md")
    right = client.get("/partials/side/right").text
    assert 'aria-label="List: Today"' in right and 'aria-label="List: Sageframe next"' in right
    assert '<span class="text">stretch</span>' in right and "water the plants" not in right
    assert '<li class="item sub" data-pos="1" data-sub="0">' in right  # under call the plumber
    tasks = lists.parse((EXAMPLES / "tasks.md").read_text(encoding="utf-8"))
    assert any(item.daily for item in tasks.lists[0].items)
    assert tasks.render() == (EXAMPLES / "tasks.md").read_text(encoding="utf-8")
