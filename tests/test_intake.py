"""Pushes: the token, inventory storage, page sets, and refusals that keep the last good copy."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jikido import storage
from jikido.app import create_app
from jikido.config import Settings
from tests.conftest import AUTH, make_tar

GOOD = b"# a comment kept as sent\nhosts:\n  alpha: {addresses: [192.0.2.10]}\n"


def test_push_needs_the_token(client: TestClient) -> None:
    assert client.post("/push/inventory/hosts", content=GOOD).status_code == 401
    wrong = {"Authorization": "Bearer nope"}
    assert client.post("/push/inventory/hosts", content=GOOD, headers=wrong).status_code == 401


def test_pushes_off_without_a_token(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path, push_token=None)))
    response = client.post("/push/inventory/hosts", content=GOOD, headers=AUTH)
    assert response.status_code == 503


def test_inventory_stored_as_sent(client: TestClient, settings: Settings) -> None:
    response = client.post("/push/inventory/hosts", content=GOOD, headers=AUTH)
    assert response.json() == {"stored": "hosts.yaml", "entries": 1}
    assert (settings.data_dir / "inventory" / "hosts.yaml").read_bytes() == GOOD


def test_bad_inventory_refused_and_last_good_kept(client: TestClient, settings: Settings) -> None:
    client.post("/push/inventory/hosts", content=GOOD, headers=AUTH)
    bad = b"hosts:\n  alpha: {addresses: 192.0.2.10}\n"
    response = client.post("/push/inventory/hosts", content=bad, headers=AUTH)
    assert response.status_code == 422
    assert "hosts.alpha.addresses" in response.json()["detail"]
    assert (settings.data_dir / "inventory" / "hosts.yaml").read_bytes() == GOOD


def test_undocumented_field_refused_and_named(client: TestClient, settings: Settings) -> None:
    bad = b"services:\n  wiki: {host: alpha, status: active, port: 8080}\n"
    response = client.post("/push/inventory/services", content=bad, headers=AUTH)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "services.yaml" in detail and "services.wiki.port" in detail
    assert not (settings.data_dir / "inventory" / "services.yaml").exists()


@pytest.mark.parametrize("name", ["iot", "networks", "moca"])
def test_unknown_inventory_file_refused(client: TestClient, name: str) -> None:
    response = client.post(f"/push/inventory/{name}", content=b"a: 1", headers=AUTH)
    assert response.status_code == 422
    assert "devices, hosts, services" in response.json()["detail"]


@pytest.mark.parametrize(
    ("body", "status"), [(b"", 400), (b"\xff\xfe", 422), (b"x" * (5 * 1024 * 1024 + 1), 413)]
)
def test_unusable_bodies(client: TestClient, body: bytes, status: int) -> None:
    assert client.post("/push/inventory/hosts", content=body, headers=AUTH).status_code == status


def test_pages_stored_and_served(client: TestClient) -> None:
    archive = make_tar(
        {
            "inventory/pages/index.html": b"<a href='../../ops/rack/map.html'>map</a>",
            "./ops/rack/map.html": b"<p>rack</p>",
        }
    )
    response = client.post("/push/pages/config", content=archive, headers=AUTH)
    assert response.json() == {"stored": "config", "files": 2}
    page = client.get("/docs/config/inventory/pages/index.html")
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert client.get("/docs/config/ops/rack/map.html").text == "<p>rack</p>"


def test_a_new_set_replaces_the_old_whole(client: TestClient, settings: Settings) -> None:
    client.post("/push/pages/config", content=make_tar({"a.html": b"1"}), headers=AUTH)
    client.post("/push/pages/config", content=make_tar({"b.html": b"2"}), headers=AUTH)
    assert client.get("/docs/config/a.html").status_code == 404
    assert client.get("/docs/config/b.html").text == "2"
    leftovers = [p.name for p in (settings.data_dir / "docs").iterdir() if p.name != "config"]
    assert leftovers == []


@pytest.mark.parametrize(
    ("archive", "reason"),
    [
        (b"not a tar", "not a gzipped tar"),
        (make_tar({}), "no files"),
        (make_tar({"../escape.html": b"x"}), "refused path"),
        (make_tar({"/etc/x.html": b"x"}), "refused path"),
        (make_tar({"run.sh": b"x"}), "refused file type"),
        (make_tar({"a.html": b"x"}, symlink="link.html"), "only regular files"),
    ],
)
def test_bad_page_sets_refused(
    client: TestClient, settings: Settings, archive: bytes, reason: str
) -> None:
    client.post("/push/pages/config", content=make_tar({"keep.html": b"k"}), headers=AUTH)
    response = client.post("/push/pages/config", content=archive, headers=AUTH)
    assert response.status_code == 422
    assert reason in response.json()["detail"]
    assert client.get("/docs/config/keep.html").text == "k"
    assert sorted(p.name for p in (settings.data_dir / "docs").iterdir()) == ["config"]


def test_page_set_limits(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage, "MAX_PAGE_FILES", 1)
    two = make_tar({"a.html": b"1", "b.html": b"2"})
    assert "limit is 1" in client.post("/push/pages/s", content=two, headers=AUTH).text
    monkeypatch.setattr(storage, "MAX_PAGE_FILES", 500)
    monkeypatch.setattr(storage, "MAX_PAGE_BYTES", 1)
    assert "larger than" in client.post("/push/pages/s", content=two, headers=AUTH).text


def test_page_set_name_checked(client: TestClient) -> None:
    archive = make_tar({"a.html": b"1"})
    assert client.post("/push/pages/Bad.Name", content=archive, headers=AUTH).status_code == 422


def test_the_pages_set_is_the_pages_own(client: TestClient, settings: Settings) -> None:
    # A push replaces its whole folder, so it never lands on the pages uploaded from the menu.
    archive = make_tar({"a.html": b"1"})
    response = client.post("/push/pages/pages", content=archive, headers=AUTH)
    assert response.status_code == 422
    assert "the page's own set" in response.json()["detail"]
    assert not (settings.data_dir / "docs" / "pages").exists()
