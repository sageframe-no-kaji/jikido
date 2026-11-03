"""The inventory's format: Jikidō's own, published in docs/inventory.md, checked on every push.

Three files, each a top-level mapping of entry name to entry: services, hosts, devices. Only the
fields Jikidō acts on are in the format, and every model is strict: an undocumented field is
refused and named, so a source that drifts fails at push time and is never quietly misread. A
field joins the format in the work that first reads it.
"""

import yaml
from pydantic import BaseModel, Field, ValidationError

from jikido.page import Strict, Url


class Service(Strict):
    host: str
    status: str
    name: str | None = None
    container: str | None = None
    check: bool = True
    launcher: bool = True


class Host(Strict):
    """A machine to ping. It is live when `status` is unset or `active`."""

    addresses: list[str] = Field(default_factory=list)
    status: str | None = None
    check: bool = True


class Device(Strict):
    """Anything else on the network, listed on the devices page and found in the bar under `@`."""

    title: str | None = None
    status: str | None = None
    address: str | None = None
    kind: str | None = None
    where: str | None = None
    url: Url | None = None


class ServicesFile(Strict):
    services: dict[str, Service]


class HostsFile(Strict):
    hosts: dict[str, Host]


class DevicesFile(Strict):
    devices: dict[str, Device]


SCHEMAS: dict[str, type[BaseModel]] = {
    "services": ServicesFile,
    "hosts": HostsFile,
    "devices": DevicesFile,
}


class InventoryError(ValueError):
    """A pushed file that does not match its schema; the message names the row."""


def validate(name: str, text: str) -> BaseModel:
    """Parse and check one inventory file; raise InventoryError naming every bad field."""
    schema = SCHEMAS.get(name)
    if schema is None:
        raise InventoryError(
            f"unknown inventory file {name!r}; Jikidō takes {', '.join(sorted(SCHEMAS))}"
        )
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
