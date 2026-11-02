"""Reports as a public push contract, durable current state and visible watch findings."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from jikido.app import create_app
from jikido.config import Settings
from jikido.reports import MAX_REPORT_BYTES, Entry, Report, ReportStore, Saved
from jikido.watch import Finding, Watch, Watched, host, service
from tests.conftest import AUTH

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)
PAYLOAD = {
    "reporter": "health-box",
    "expected_every": 300,
    "title": "Host health",
    "entries": [
        {
            "subject": "host:box",
            "state": "warn",
            "problem": "reboot pending",
            "action": "reboot box",
            "link": "https://console.example.com/box",
        }
    ],
}


def report(**changes: object) -> Report:
    return Report.model_validate(PAYLOAD | changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"reporter": "../outside"},
        {"reporter": "Uppercase"},
        {"reporter": "a" * 65},
        {"expected_every": 0},
        {"expected_every": True},
        {"expected_every": "300"},
        {"expected_every": 10**30},
        {"received": "2026-11-02T12:00:00Z"},
        {"entries": [{"subject": "box", "state": "ok"}]},
        {"entries": [{"subject": "host:", "state": "ok"}]},
        {"entries": [{"subject": "host:box\nnext", "state": "ok"}]},
        {"entries": [{"subject": "reporter:health-box", "state": "ok"}]},
        {"entries": [{"subject": "host:box", "state": "red"}]},
        {"entries": [{"subject": "host:box", "state": "warn", "problem": "pending"}]},
        {"entries": [{"subject": "host:box", "state": "fail", "action": "look"}]},
        {"entries": [{"subject": "host:box", "state": "ok", "link": "javascript:alert(1)"}]},
        {"entries": [{"subject": "host:box", "state": "ok", "link": "https://[broken"}]},
        {"entries": [{"subject": "host:box", "state": "ok", "link": "https://a b/"}]},
        {"entries": [{"subject": "host:box", "state": "ok"}] * 2},
        {"entries": [{"subject": f"backup:{n}", "state": "ok"} for n in range(1001)]},
    ],
)
def test_report_refuses_invalid_documents(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        report(**changes)


def test_store_preserves_since_and_replaces_the_whole_report(tmp_path: Path) -> None:
    store = ReportStore(tmp_path)
    first = store.save(report(), NOW)
    again = store.save(report(), NOW + timedelta(seconds=300))
    assert again.received > first.received
    assert again.since == {"host:box": NOW}
    corrected = report(entries=[report().entries[0].model_dump() | {"action": "schedule a reboot"}])
    assert store.save(corrected, NOW + timedelta(seconds=400)).since == again.since
    changed = report(entries=[{"subject": "host:box", "state": "ok"}])
    assert store.save(changed, NOW + timedelta(seconds=500)).since == {
        "host:box": NOW + timedelta(seconds=500)
    }
    empty = store.save(report(entries=[]), NOW + timedelta(seconds=600))
    assert empty.since == {}
    assert ReportStore(tmp_path).read("health-box") == empty


def test_staleness_boundary_and_old_failure_are_independent(tmp_path: Path) -> None:
    store = ReportStore(tmp_path)
    current = report(entries=[report().entries[0].model_dump() | {"state": "fail"}])
    saved = store.save(current, NOW)
    assert "reporter:health-box" not in saved.findings(NOW + timedelta(seconds=600))
    findings = saved.findings(NOW + timedelta(seconds=601))
    assert findings["reporter:health-box"].state == "warn"
    assert findings["reporter:health-box"].since == NOW
    assert findings["host:box"].problem == "reboot pending"
    assert findings["host:box"].state == "fail"
    fresh = store.save(current, NOW + timedelta(seconds=601))
    assert "reporter:health-box" not in fresh.findings(NOW + timedelta(seconds=602))
    assert fresh.findings(NOW + timedelta(seconds=602))["host:box"].state == "fail"


def test_bad_stored_documents_are_named_and_a_push_repairs_them(tmp_path: Path) -> None:
    store = ReportStore(tmp_path)
    assert store.load() == ([], [])
    store.directory.mkdir()
    (store.directory / "health-box.json").write_text("not JSON")
    assert store.load()[1] == ["reports/health-box.json: cannot read a valid report; push it again"]
    saved = store.save(report(), NOW)
    assert store.load() == ([saved], [])
    (store.directory / "other.json").write_text(saved.model_dump_json())
    assert "other.json" in store.load()[1][0]
    with pytest.raises(ValueError, match="invalid reporter"):
        store.read("../outside")


@pytest.mark.parametrize(
    "changes",
    [
        {"received": datetime(2026, 11, 2)},
        {"since": {}},
        {"since": {"host:box": NOW + timedelta(seconds=1)}},
    ],
)
def test_saved_times_are_aware_complete_and_not_future(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Saved.model_validate(
            {"report": report(), "received": NOW, "since": {"host:box": NOW}} | changes
        )


def test_clock_moving_back_does_not_write_an_invalid_envelope(tmp_path: Path) -> None:
    store = ReportStore(tmp_path)
    store.save(report(), NOW)
    assert store.save(report(), NOW - timedelta(seconds=10)).since == {
        "host:box": NOW - timedelta(seconds=10)
    }


def test_push_auth_validation_and_last_good_copy(client: TestClient, settings: Settings) -> None:
    url = "/push/report/health-box"
    assert client.post(url, json=PAYLOAD).status_code == 401
    assert not (settings.data_dir / "reports").exists()
    response = client.post(url, json=PAYLOAD, headers=AUTH)
    assert response.status_code == 200
    assert response.json()["stored"] == "health-box.json"
    store = ReportStore(settings.data_dir)
    original = store.read("health-box")
    original_bytes = (store.directory / "health-box.json").read_bytes()
    for body in [PAYLOAD | {"expected_every": 0}, PAYLOAD | {"received": NOW.isoformat()}]:
        assert client.post(url, json=body, headers=AUTH).status_code == 422
        assert store.read("health-box") == original
    assert client.post("/push/report/other", json=PAYLOAD, headers=AUTH).status_code == 422
    assert client.post(url, content=b"{", headers=AUTH).status_code == 422
    assert client.post(url, content=b"", headers=AUTH).status_code == 400
    assert client.post(url, content=b"x" * (MAX_REPORT_BYTES + 1), headers=AUTH).status_code == 413
    assert store.read("health-box") == original
    assert (store.directory / "health-box.json").read_bytes() == original_bytes


def test_reports_are_off_without_a_token(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path, push_token=None)))
    assert client.post("/push/report/health-box", json=PAYLOAD).status_code == 503


def test_report_only_service_and_action_survive_restart(settings: Settings) -> None:
    settings.data_dir.mkdir()
    (settings.data_dir / "page.yaml").write_text(
        "services:\n  printer: {title: Printer, url: https://printer.example.com, check: false}\n"
        "columns:\n- - group: Work\n    items: [printer]\n"
        "notes: {printer: an old note}\n"
    )
    client = TestClient(create_app(settings))
    entry = {
        "subject": "service:printer",
        "state": "fail",
        "problem": "paper jam",
        "action": "clear the paper tray",
        "link": "https://printer.example.com/help",
    }
    payload = PAYLOAD | {"entries": [entry]}
    assert client.post("/push/report/health-box", json=payload, headers=AUTH).status_code == 200
    restarted = TestClient(create_app(settings))
    whole = restarted.get("/").text
    assert 'data-key="printer" class="fail"' in whole
    assert "clear the paper tray" in whole and "an old note" not in whole
    assert 'href="https://printer.example.com/help"' in whole
    assert "Host health" in restarted.get("/partials/side/right").text
    assert (
        restarted.post(
            "/push/report/health-box", json=payload | {"entries": []}, headers=AUTH
        ).status_code
        == 200
    )
    assert 'class="fail"' not in restarted.get("/partials/grid").text
    assert 'aria-label="Act now"' not in restarted.get("/").text
    assert "Host health" not in restarted.get("/partials/side/right").text


def test_host_warning_colors_unchecked_services_and_clears(
    client: TestClient, settings: Settings
) -> None:
    settings.data_dir.mkdir()
    (settings.data_dir / "page.yaml").write_text(
        "services:\n  a: {title: A, url: https://a.example.com, host: box, check: false}\n"
        "columns:\n- - group: Work\n    items: [a]\n"
    )
    assert client.post("/push/report/health-box", json=PAYLOAD, headers=AUTH).status_code == 200
    assert 'data-key="a" class="warn"' in client.get("/partials/grid").text
    left = client.get("/partials/side/left").text
    assert 'aria-label="Maintenance"' in left and "reboot box" in left
    assert 'aria-label="Act now"' not in left
    clear = PAYLOAD | {"entries": [{"subject": "host:box", "state": "ok"}]}
    assert client.post("/push/report/health-box", json=clear, headers=AUTH).status_code == 200
    assert 'class="warn"' not in client.get("/partials/grid").text
    assert 'aria-label="Maintenance"' not in client.get("/").text


def test_arbitrary_subjects_staleness_escaping_and_widget_placement(settings: Settings) -> None:
    store = ReportStore(settings.data_dir)
    saved = store.save(
        report(
            title="Backups <today>",
            entries=[
                {
                    "subject": "backup:home",
                    "state": "fail",
                    "problem": "<script>bad()</script>",
                    "action": "inspect the last backup",
                }
            ],
        ),
        datetime.now(UTC) - timedelta(hours=1),
    )
    (settings.data_dir / "page.yaml").write_text(
        "widgets: {left: [report:health-box], right: [act-now, maintenance]}\n"
    )
    client = TestClient(create_app(settings))
    left = client.get("/partials/side/left").text
    right = client.get("/partials/side/right").text
    assert "Backups &lt;today&gt;" in left
    assert "no report received" in right and "inspect the last backup" in right
    assert "<script>bad()" not in left and "&lt;script&gt;" in left
    assert store.read("health-box") == saved  # rendering never writes the report
    (store.directory / "broken.json").write_text("broken")
    assert "reports/broken.json" in client.get("/").text


def test_no_report_widget_for_an_unselected_report(client: TestClient, settings: Settings) -> None:
    ReportStore(settings.data_dir).save(report(), datetime.now(UTC))
    (settings.data_dir / "page.yaml").write_text("widgets: {right: [report:other]}\n")
    assert "Host health" not in client.get("/partials/side/right").text
    assert "reboot pending" in client.get("/partials/side/left").text


def test_watch_combines_sources_and_keeps_report_action_at_equal_severity() -> None:
    watch = Watch()
    watch.publish("checker", {service("a"): Finding("fail", "answered 502", NOW)})
    snapshot = watch.copy()
    snapshot.publish(
        "reports",
        {
            service("a"): Finding("fail", "exited", NOW + timedelta(seconds=10), "open the logs"),
            host("box"): Finding("warn", "reboot pending", NOW, "reboot box"),
            "backup:home": Finding("warn", "late", NOW, "inspect the schedule"),
        },
    )
    picture = snapshot.picture({"a": Watched("a", "A", "box", "old note")})
    assert picture.states == {"a": "fail"}
    assert picture.act_now[0].where == "open the logs"
    assert {line.title for line in picture.maintenance} == {"box", "home"}
    assert watch.subjects() == {service("a")}
    snapshot.publish("checker", {})
    snapshot.publish("reports", {})
    assert snapshot.picture({}).act_now == []


def test_json_contract_has_no_sender_owned_times() -> None:
    encoded = json.loads(report().model_dump_json())
    assert set(encoded) == {"reporter", "expected_every", "title", "entries"}
    assert Entry(subject="project:example", state="ok").action == ""
