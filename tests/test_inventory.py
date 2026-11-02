"""The inventory format: three strict files, what is valid, and how a refusal names the row."""

import pytest

from jikido.inventory import DevicesFile, InventoryError, entry_count, validate

SERVICES = """
services:
  paperless: {host: alpha, status: active, container: paperless, name: paperless}
  router: {host: beta, status: active, check: false, launcher: false}
"""
HOSTS = """
hosts:
  alpha: {addresses: [192.0.2.10, 198.51.100.10]}
  retired: {status: stopped}
"""
DEVICES = """
devices:
  ap: {title: Hall AP, status: active, address: 192.0.2.20, kind: access point}
  Garage Sensor: {where: garage shelf, url: sensor.example.net}
"""


@pytest.mark.parametrize(
    ("name", "text", "rows"),
    [("services", SERVICES, 2), ("hosts", HOSTS, 2), ("devices", DEVICES, 2)],
)
def test_valid_files(name: str, text: str, rows: int) -> None:
    assert entry_count(validate(name, text)) == rows


def test_defaults() -> None:
    router = validate("services", SERVICES).model_dump()["services"]["router"]
    assert router["check"] is False and router["launcher"] is False
    paperless = validate("services", SERVICES).model_dump()["services"]["paperless"]
    assert paperless["check"] is True and paperless["launcher"] is True
    retired = validate("hosts", HOSTS).model_dump()["hosts"]["retired"]
    assert retired == {"addresses": [], "status": "stopped", "check": True}


def test_device_fields() -> None:
    model = validate("devices", DEVICES)
    assert isinstance(model, DevicesFile)
    assert model.devices["ap"].title == "Hall AP"
    assert model.devices["Garage Sensor"].title is None  # the key stands in
    assert model.devices["Garage Sensor"].url == "https://sensor.example.net"


@pytest.mark.parametrize(
    ("name", "text", "named"),
    [
        ("services", "services:\n  wiki: {host: a, status: active, port: 80}\n", r"wiki\.port"),
        ("services", "services:\n  wiki: {host: a, status: active, tunnel: true}\n", "tunnel"),
        ("services", "services:\n  wiki: {host: a, status: active, notes: x}\n", "notes"),
        ("hosts", "hosts:\n  alpha: {network: {ip_lan: 192.0.2.1}}\n", r"alpha\.network"),
        ("devices", "devices:\n  ap: {vlan: INFRA}\n", r"ap\.vlan"),
        ("devices", "devices:\n  ap: {check: true}\n", r"ap\.check"),
        ("hosts", "hosts: {}\nvlans: {}\n", r"\bvlans\b"),
    ],
)
def test_undocumented_fields_refused(name: str, text: str, named: str) -> None:
    with pytest.raises(InventoryError, match=named):
        validate(name, text)


def test_refusal_names_the_file_row_and_field() -> None:
    with pytest.raises(InventoryError, match=r"^services\.yaml: services\.paperless\.check"):
        validate("services", "services:\n  paperless: {host: a, status: active, check: maybe}\n")


def test_missing_required_field_is_named() -> None:
    with pytest.raises(InventoryError, match=r"services\.alpha\.host"):
        validate("services", "services:\n  alpha: {status: active}\n")


def test_device_url_refuses_script_schemes() -> None:
    with pytest.raises(InventoryError, match="refused URL scheme"):
        validate("devices", "devices:\n  ap: {url: 'javascript:alert(1)'}\n")


@pytest.mark.parametrize("name", ["iot", "networks", "secrets"])
def test_other_files_refused_naming_the_three(name: str) -> None:
    with pytest.raises(InventoryError, match="Jikidō takes devices, hosts, services"):
        validate(name, "a: 1")


def test_not_yaml() -> None:
    with pytest.raises(InventoryError, match="not valid YAML"):
        validate("hosts", "hosts: [unclosed")


def test_not_a_mapping() -> None:
    with pytest.raises(InventoryError, match="mapping at the top level"):
        validate("hosts", "- a\n- b\n")
