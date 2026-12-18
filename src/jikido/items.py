"""Items: everything the page can show or launch, from `page.yaml` and the pushed inventory.

An inventory row launches at the page's URL pattern when it has `launcher: true` and a `name`.
A public site behind a tunnel opens the same way: its `name` is the public hostname. A row with
no `name` has no address a browser can use, so it can sit in a group as plain text but is not
launchable.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

from jikido.inventory import (
    Device,
    DevicesFile,
    Host,
    HostsFile,
    InventoryError,
    Service,
    ServicesFile,
    validate,
)
from jikido.page import IMAGE_SUFFIXES, Links, Page


@dataclass(frozen=True)
class Item:
    key: str
    title: str
    url: str | None
    host: str | None
    icon: str | None = None

    @property
    def icon_file(self) -> bool:
        """The icon is an image in icons/, not an MDI name."""
        return self.icon is not None and self.icon.lower().endswith(IMAGE_SUFFIXES)


@dataclass(frozen=True)
class GroupView:
    title: str
    items: list[Item]


@dataclass(frozen=True)
class Catalog:
    """Every known item by key, the grid resolved to items, and what could not be resolved.
    `new` is every launchable inventory service no group holds and none has dismissed."""

    items: dict[str, Item]
    columns: list[list[GroupView]]
    notices: list[str]
    new: list[Item] = field(default_factory=list)
    cameras: Item | None = None

    def launchable(self) -> list[Item]:
        """Items the bar can open."""
        links = [item for item in self.items.values() if item.url is not None]
        return [self.cameras, *links] if self.cameras else links


def launch_url(service: Service, links: Links) -> str | None:
    """Where a service opens, or None when it has no address by name."""
    if not service.launcher or not service.name or service.status != "active":
        return None
    if "{domain}" in links.pattern and not links.domain:
        return None
    return links.pattern.replace("{name}", service.name).replace("{domain}", links.domain or "")


def load_services(data_dir: Path) -> tuple[dict[str, Service], list[str]]:
    """The last pushed services.yaml; no file means no inventory."""
    path = data_dir / "inventory" / "services.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, []
    try:
        model = cast(ServicesFile, validate("services", text))
    except InventoryError as exc:
        return {}, [str(exc)]
    return model.services, []


def load_hosts(data_dir: Path) -> tuple[dict[str, Host], list[str]]:
    """The last pushed hosts.yaml; no file means no hosts to ping."""
    path = data_dir / "inventory" / "hosts.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, []
    try:
        model = cast(HostsFile, validate("hosts", text))
    except InventoryError as exc:
        return {}, [str(exc)]
    return model.hosts, []


def load_devices(data_dir: Path) -> tuple[dict[str, Device], list[str]]:
    """The last pushed devices.yaml; no file means no devices."""
    path = data_dir / "inventory" / "devices.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}, []
    try:
        model = cast(DevicesFile, validate("devices", text))
    except InventoryError as exc:
        return {}, [str(exc)]
    return model.devices, []


@dataclass(frozen=True)
class DeviceEntry:
    """A device as the bar and the devices page show it. `line` is the lighter text beside
    the title: kind, where and address, whichever are set."""

    key: str
    title: str
    url: str | None
    address: str | None
    kind: str | None
    where: str | None
    status: str | None
    line: str

    @property
    def active(self) -> bool:
        """In the bar: a status that is unset or `active`."""
        return self.status in (None, "active")


def device_entries(devices: dict[str, Device]) -> list[DeviceEntry]:
    """Every device, sorted by where (none last), then title, then key."""
    entries = [
        DeviceEntry(
            key=key,
            title=device.title or key,
            url=device.url,
            address=device.address,
            kind=device.kind,
            where=device.where,
            status=device.status,
            line=" · ".join(v for v in (device.kind, device.where, device.address) if v),
        )
        for key, device in devices.items()
    ]
    return sorted(
        entries, key=lambda e: (e.where is None, (e.where or "").lower(), e.title.lower(), e.key)
    )


def merge_hosts(page: Page, inventory: dict[str, Host]) -> tuple[dict[str, Host], list[str]]:
    """Every known host: the inventory's, and the page's, which win a name they share."""
    hosts = dict(inventory)
    notices: list[str] = []
    for name, own in page.hosts.items():
        if name in hosts:
            notices.append(f"page.yaml: host {name!r} is also in the inventory; the page's wins")
        hosts[name] = Host(addresses=list(own.addresses), check=own.check)
    return hosts, notices


def load_all_hosts(data_dir: Path, page: Page) -> tuple[dict[str, Host], list[str]]:
    """The pushed hosts merged with the page's, and every notice about either."""
    inventory, problems = load_hosts(data_dir)
    hosts, notices = merge_hosts(page, inventory)
    return hosts, problems + notices


IconDefault = Callable[[str, str], str | None]


def build(page: Page, services: dict[str, Service], icon: IconDefault | None = None) -> Catalog:
    """Resolve the page against the inventory. Page entries win a key they share with it.
    icon gives an item with no `icons:` entry its icon by name."""
    notices: list[str] = []
    items: dict[str, Item] = {}
    for key, service in services.items():
        items[key] = Item(
            key=key,
            title=page.titles.get(key) or service.name or key,
            url=launch_url(service, page.links),
            host=service.host,
            icon=page.icons.get(key),
        )
    for key, bookmark in page.bookmarks.items():
        if key in items:
            notices.append(f"page.yaml: bookmark {key!r} has the same key as a service")
        items[key] = Item(
            key=key,
            title=page.titles.get(key) or bookmark.title,
            url=bookmark.url,
            host=urlsplit(bookmark.url).hostname,
            icon=page.icons.get(key),
        )
    for key, own in page.services.items():
        if key in items:
            notices.append(f"page.yaml: service {key!r} has the same key as another item")
        items[key] = Item(
            key=key,
            title=page.titles.get(key) or own.title,
            url=own.url,
            host=own.host or urlsplit(own.url).hostname,
            icon=page.icons.get(key),
        )
    if icon is not None:
        for key, item in items.items():
            if item.icon is None:
                items[key] = replace(item, icon=icon(key, item.title))
    columns: list[list[GroupView]] = []
    for column in page.columns:
        views: list[GroupView] = []
        for group in column:
            held: list[Item] = []
            for key in group.items:
                if key not in items:
                    # Shown as its key, so every later item keeps its position for edit mode.
                    notices.append(f"page.yaml: group {group.group!r} names unknown item {key!r}")
                held.append(items.get(key) or Item(key=key, title=key, url=None, host=None))
            views.append(GroupView(title=group.group, items=held))
        columns.append(views)
    placed = {key for column in page.columns for group in column for key in group.items}
    skip = placed | set(page.dismissed) | set(page.bookmarks) | set(page.services)
    new = sorted(
        (items[key] for key in services if key not in skip and items[key].url is not None),
        key=lambda item: (item.title.lower(), item.key),
    )
    cameras = Item("cameras", "Cameras", "/cameras", None, "cctv") if page.cameras else None
    return Catalog(items=items, columns=columns, notices=notices, new=new, cameras=cameras)
