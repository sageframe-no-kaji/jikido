"""The inventory schemas: what a valid file is, and how a refusal names the row."""

import pytest

from jikido.inventory import InventoryError, entry_count, validate

SERVICES = """
services:
  paperless: {host: alpha, status: active, port: 8000, container: paperless, name: paperless}
  router: {host: beta, status: active, check: false, launcher: false, group: legacy}
"""
HOSTS = """
hosts:
  alpha: {network: {ip_lan: 192.0.2.10, ip_tailscale: null}, role: docker, summary: a host}
"""
DEVICES = "devices:\n  ap: {status: active, vlan: INFRA, ip: 192.0.2.20, label: AP}\n"
IOT = "iot:\n  bulb: {status: active, vlan: IOT, type: light}\n"
NETWORKS = "vlans:\n  infra: {id: 10, subnet: 192.0.2.0/24, ranges: [{start: 1, end: 9}]}\n"


@pytest.mark.parametrize(
    ("name", "text", "rows"),
    [
        ("services", SERVICES, 2),
        ("hosts", HOSTS, 1),
        ("devices", DEVICES, 1),
        ("iot", IOT, 1),
        ("networks", NETWORKS, 1),
    ],
)
def test_valid_files(name: str, text: str, rows: int) -> None:
    assert entry_count(validate(name, text)) == rows


def test_service_defaults_and_unknown_fields_kept() -> None:
    model = validate("services", SERVICES)
    router = model.model_dump()["services"]["router"]
    assert router["check"] is False
    assert router["group"] == "legacy"
    assert model.model_dump()["services"]["paperless"]["tunnel"] is False


def test_refusal_names_the_row_and_field() -> None:
    with pytest.raises(InventoryError, match=r"services\.paperless\.port"):
        validate("services", "services:\n  paperless: {host: a, status: active, port: http}\n")


def test_missing_required_field_is_named() -> None:
    with pytest.raises(InventoryError, match=r"hosts\.alpha\.network"):
        validate("hosts", "hosts:\n  alpha: {role: docker}\n")


def test_unknown_file() -> None:
    with pytest.raises(InventoryError, match="unknown inventory file"):
        validate("secrets", "a: 1")


def test_not_yaml() -> None:
    with pytest.raises(InventoryError, match="not valid YAML"):
        validate("hosts", "hosts: [unclosed")


def test_not_a_mapping() -> None:
    with pytest.raises(InventoryError, match="mapping at the top level"):
        validate("hosts", "- a\n- b\n")
