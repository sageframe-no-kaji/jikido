"""Items: launch URLs from the inventory, page entries, the grid resolved against both, and
devices as the bar and the devices page show them."""

from pathlib import Path

import pytest

from jikido.inventory import Device, Host, Service
from jikido.items import (
    build,
    device_entries,
    launch_url,
    load_all_hosts,
    load_devices,
    load_hosts,
    load_services,
)
from jikido.page import Links, parse

LINKS = Links(domain="example.net")


def service(**fields: object) -> Service:
    return Service.model_validate({"host": "box", "status": "active", **fields})


@pytest.mark.parametrize(
    ("fields", "url"),
    [
        ({"name": "paperless"}, "https://paperless.example.net"),
        ({"name": "redirect", "launcher": False}, None),
        ({}, None),  # no name: no address by name
        ({"name": "old", "status": "retired"}, None),
    ],
)
def test_launch_url(fields: dict[str, object], url: str | None) -> None:
    assert launch_url(service(**fields), LINKS) == url


def test_launch_url_needs_a_domain_only_if_the_pattern_does() -> None:
    assert launch_url(service(name="a"), Links()) is None
    assert launch_url(service(name="a"), Links(pattern="http://{name}.lan")) == "http://a.lan"


def test_load_services(tmp_path: Path) -> None:
    assert load_services(tmp_path) == ({}, [])
    inventory = tmp_path / "inventory"
    inventory.mkdir()
    (inventory / "services.yaml").write_text("services:\n  a: {host: box, status: active}\n")
    services, notices = load_services(tmp_path)
    assert list(services) == ["a"] and notices == []
    (inventory / "services.yaml").write_text("services:\n  a: {status: active}\n")
    services, notices = load_services(tmp_path)
    assert services == {} and "services.a.host" in notices[0]


def test_build() -> None:
    page = parse(
        """
links: {domain: example.net}
columns:
  - - group: Work
      items: [box-paperless, vine, mqtt, ghost]
  - - group: Home
      items: [printer]
bookmarks:
  vine: {title: Amazon Vine, url: https://www.example.com/vine}
services:
  printer: {title: Printer, url: http://printer.example.net}
titles:
  box-paperless: Paperless
"""
    )
    services = {
        "box-paperless": service(name="paperless"),
        "mqtt": service(),
    }
    catalog = build(page, services)
    work, home = catalog.columns[0][0], catalog.columns[1][0]
    # An unknown key keeps its place, as plain text, so positions match page.yaml
    assert [i.title for i in work.items] == ["Paperless", "Amazon Vine", "mqtt", "ghost"]
    assert work.items[3].url is None
    assert work.items[0].url == "https://paperless.example.net"
    assert work.items[0].host == "box"
    assert work.items[1].host == "www.example.com"
    assert work.items[2].url is None
    assert home.items[0].host == "printer.example.net"
    assert catalog.notices == ["page.yaml: group 'Work' names unknown item 'ghost'"]
    assert [i.key for i in catalog.launchable()] == ["box-paperless", "vine", "printer"]


def test_page_entries_win_a_shared_key() -> None:
    page = parse(
        """
bookmarks: {a: {title: Bookmark A, url: https://a.example.com}}
services: {a: {title: Own A, url: https://own.example.com, host: here}}
"""
    )
    catalog = build(page, {"a": service(name="a")})
    assert catalog.items["a"].title == "Own A"
    assert catalog.items["a"].host == "here"
    assert len(catalog.notices) == 2


def test_icons() -> None:
    page = parse(
        "icons: {a: bookshelf, b: Logo.SVG}\nbookmarks: {b: {title: B, url: b.example.com}}\n"
    )
    catalog = build(page, {"a": service(name="a"), "c": service(name="c")})
    assert (catalog.items["a"].icon, catalog.items["a"].icon_file) == ("bookshelf", False)
    assert (catalog.items["b"].icon, catalog.items["b"].icon_file) == ("Logo.SVG", True)
    assert (catalog.items["c"].icon, catalog.items["c"].icon_file) == (None, False)


def test_default_icons_and_new_services() -> None:
    page = parse(
        """
links: {domain: example.net}
columns:
  - - group: Work
      items: [box-paperless]
bookmarks:
  shared: {title: Shared, url: https://s.example.com}
icons: {box-paperless: file}
dismissed: [box-mail]
"""
    )
    services = {
        "box-paperless": service(name="paperless"),
        "box-mail": service(name="mail"),
        "box-zulu": service(name="zulu"),
        "box-alpha": service(name="alpha"),
        "box-db": service(),
        "shared": service(name="shared"),
    }
    catalog = build(page, services, lambda key, title: f"{title}-icon")
    assert catalog.items["box-paperless"].icon == "file"  # an icons: entry wins
    assert catalog.items["box-alpha"].icon == "alpha-icon"
    # launchable, in no group, not dismissed, not shadowed by a page entry; by title
    assert [item.key for item in catalog.new] == ["box-alpha", "box-zulu"]
    assert build(page, services).items["box-alpha"].icon is None


def test_load_hosts(tmp_path: Path) -> None:
    assert load_hosts(tmp_path) == ({}, [])
    inventory = tmp_path / "inventory"
    inventory.mkdir()
    (inventory / "hosts.yaml").write_text("hosts:\n  box: {addresses: [192.0.2.1]}\n")
    hosts, notices = load_hosts(tmp_path)
    assert hosts["box"].addresses == ["192.0.2.1"] and notices == []
    (inventory / "hosts.yaml").write_text("hosts:\n  box: {role: nas}\n")
    hosts, notices = load_hosts(tmp_path)
    assert hosts == {} and "hosts.box.role" in notices[0]


def test_page_hosts_win_a_shared_name(tmp_path: Path) -> None:
    inventory = tmp_path / "inventory"
    inventory.mkdir()
    (inventory / "hosts.yaml").write_text(
        "hosts:\n  box: {addresses: [192.0.2.1]}\n  far: {addresses: [198.51.100.2]}\n"
    )
    page = parse(
        "hosts:\n  box: {addresses: [192.0.2.9], check: false}\n  attic: {addresses: [a]}\n"
    )
    hosts, notices = load_all_hosts(tmp_path, page)
    assert hosts["box"] == Host(addresses=["192.0.2.9"], check=False)
    assert hosts["far"].addresses == ["198.51.100.2"] and hosts["attic"].addresses == ["a"]
    assert notices == ["page.yaml: host 'box' is also in the inventory; the page's wins"]
    (inventory / "hosts.yaml").write_text("hosts:\n  box: {ip: 1}\n")
    hosts, notices = load_all_hosts(tmp_path, page)
    assert sorted(hosts) == ["attic", "box"] and "hosts.box.ip" in notices[0]


def test_a_stale_hosts_file_shows_a_notice(tmp_path: Path) -> None:
    inventory = tmp_path / "inventory"
    inventory.mkdir()
    (inventory / "hosts.yaml").write_text("hosts:\n  box: {network: {ip_lan: 192.0.2.1}}\n")
    assert "hosts.box.network" in load_all_hosts(tmp_path, parse(""))[1][0]


def test_load_devices(tmp_path: Path) -> None:
    assert load_devices(tmp_path) == ({}, [])
    inventory = tmp_path / "inventory"
    inventory.mkdir()
    (inventory / "devices.yaml").write_text("devices:\n  lamp: {kind: bulb}\n")
    devices, notices = load_devices(tmp_path)
    assert devices["lamp"].kind == "bulb" and notices == []
    (inventory / "devices.yaml").write_text("devices:\n  lamp: {room: Office}\n")
    devices, notices = load_devices(tmp_path)
    assert devices == {} and "devices.lamp.room" in notices[0]


def test_device_entries() -> None:
    entries = device_entries(
        {
            "z-lamp": Device(kind="bulb", where="office"),
            "ap": Device(title="Hall AP", kind="access point", where="Hall", address="192.0.2.5"),
            "phone": Device(kind="personal"),
            "a-lamp": Device(title="lamp", where="Office", status="replacing"),
        }
    )
    # by where (none last), then title, then key
    assert [e.key for e in entries] == ["ap", "a-lamp", "z-lamp", "phone"]
    ap, old, lamp, phone = entries
    assert ap.title == "Hall AP" and ap.line == "access point · Hall · 192.0.2.5"
    assert lamp.title == "z-lamp" and lamp.line == "bulb · office"
    assert phone.line == "personal" and phone.where is None
    assert ap.active and lamp.active and not old.active
