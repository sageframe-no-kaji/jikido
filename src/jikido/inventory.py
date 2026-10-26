"""The inventory's format, written down: one schema per file, checked on every push.

Each file is a top-level mapping of entry name to entry. Fields Jikidō reads are typed; every
other field is kept and ignored, so the inventory can grow without a Jikidō release.
"""

from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError


class Entry(BaseModel):
    """Any inventory row: unknown fields are allowed and kept."""

    model_config = ConfigDict(extra="allow")


class Service(Entry):
    host: str
    status: str
    check: bool = True
    launcher: bool = True
    name: str | None = None
    port: int | None = None
    container: str | None = None
    notes: str | None = None
    tunnel: bool = False


class HostNetwork(Entry):
    ip_lan: str | None = None
    ip_tailscale: str | None = None


class Host(Entry):
    network: HostNetwork
    role: str | None = None
    summary: str | None = None
    status: str | None = None
    check: bool = True


class Device(Entry):
    status: str
    vlan: str | None = None
    ip: str | None = None
    mac: str | None = None


class Vlan(Entry):
    id: int
    subnet: str
    gateway: str | None = None
    ranges: list[dict[str, Any]] = []


class ServicesFile(BaseModel):
    services: dict[str, Service]


class HostsFile(BaseModel):
    hosts: dict[str, Host]


class DevicesFile(BaseModel):
    devices: dict[str, Device]


class IotFile(BaseModel):
    iot: dict[str, Device]


class NetworksFile(BaseModel):
    vlans: dict[str, Vlan]


SCHEMAS: dict[str, type[BaseModel]] = {
    "services": ServicesFile,
    "hosts": HostsFile,
    "devices": DevicesFile,
    "iot": IotFile,
    "networks": NetworksFile,
}


class InventoryError(ValueError):
    """A pushed file that does not match its schema; the message names the row."""


def validate(name: str, text: str) -> BaseModel:
    """Parse and check one inventory file; raise InventoryError naming every bad field."""
    schema = SCHEMAS.get(name)
    if schema is None:
        raise InventoryError(f"unknown inventory file {name!r}; expected one of {sorted(SCHEMAS)}")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise InventoryError(f"{name}.yaml is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise InventoryError(f"{name}.yaml must be a mapping at the top level")
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        problems = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
        ]
        raise InventoryError(f"{name}.yaml: " + "; ".join(problems)) from exc


def entry_count(model: BaseModel) -> int:
    """How many rows the file's one top-level mapping holds."""
    (rows,) = model.model_dump().values()
    return len(rows)
