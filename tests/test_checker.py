"""The checker: what is checked, what counts as answering, the ping, and the sweep's second look."""

import asyncio
import socket
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from jikido import checker
from jikido.checker import Checked, Checker, Target, answer, reach, targets, watched
from jikido.inventory import Host, Service
from jikido.items import Item
from jikido.page import parse
from jikido.watch import Finding, Watch, Watched, host, service

PAGE = parse(
    """
links: {domain: example.net}
bookmarks:
  shadow: {title: Shadow, url: https://shadow.example.com}
services:
  nas: {title: NAS, url: https://nas.example.org, host: box}
  quiet: {title: Quiet, url: https://quiet.example.org, check: false}
notes:
  web: restart the stack in Komodo
"""
)
SERVICE_ROWS: dict[str, dict[str, object]] = {
    "web": {"name": "web", "container": "svc-web"},
    "mqtt": {"port": 1883},
    "far": {"name": "far", "host": "away"},
    "nobody": {"host": "nowhere"},
    "unchecked": {"name": "unchecked", "check": False},
    "old": {"name": "old", "status": "retired"},
    "shadow": {"name": "shadow"},
}
SERVICES = {
    key: Service.model_validate({"host": "box", "status": "active", **fields})
    for key, fields in SERVICE_ROWS.items()
}
HOSTS = {
    name: Host.model_validate(fields)
    for name, fields in {
        "box": {"network": {"ip_lan": "192.0.2.10", "ip_tailscale": "198.51.100.10"}},
        "away": {"network": {"ip_tailscale": "198.51.100.20"}},
        "off": {"network": {"ip_lan": "192.0.2.30"}, "status": "stopped"},
        "blank": {"network": {}},
        "lid": {"network": {"ip_lan": "192.0.2.40"}, "check": False},
    }.items()
}


def test_checked() -> None:
    assert checker.checked(PAGE, SERVICES) == {
        "web": Checked("https://web.example.net", "box", "svc-web"),
        "mqtt": Checked(None, "box", None),
        "far": Checked("https://far.example.net", "away", None),
        "nobody": Checked(None, "nowhere", None),
        "nas": Checked("https://nas.example.org", "box", None),
    }


def test_targets() -> None:
    assert targets(PAGE, SERVICES, HOSTS) == [
        Target(service("web"), url="https://web.example.net"),
        Target(service("far"), url="https://far.example.net"),
        Target(service("nas"), url="https://nas.example.org"),
        Target(host("box"), addresses=("192.0.2.10", "198.51.100.10")),
        Target(host("away"), addresses=("198.51.100.20",)),
    ]


def test_targets_without_an_inventory() -> None:
    assert targets(PAGE, {}, {}) == [Target(service("nas"), url="https://nas.example.org")]


def test_watched() -> None:
    items = {key: Item(key, key.upper(), None, None) for key in ["web", "mqtt", "far", "nas"]}
    assert watched(PAGE, SERVICES, HOSTS, items) == {
        "web": Watched("web", "WEB", "box", "restart the stack in Komodo"),
        "mqtt": Watched("mqtt", "MQTT", "box", "on box"),
        "far": Watched("far", "FAR", "away", "on away"),
        "nas": Watched("nas", "NAS", "box", "on box"),
    }
    assert watched(PAGE, SERVICES, {}, items)["far"] == Watched("far", "FAR", None, "on away")


def test_watched_where_with_no_host() -> None:
    page = parse("services:\n  nas: {title: NAS, url: https://nas.example.org}\n")
    found = watched(page, {}, {}, {"nas": Item("nas", "NAS", None, None)})
    assert found == {"nas": Watched("nas", "NAS", None, "")}


@pytest.mark.parametrize(
    ("respond", "problem"),
    [
        (lambda _: httpx.Response(200), None),
        (lambda _: httpx.Response(302, headers={"Location": "/login"}), None),
        (lambda _: httpx.Response(401), None),
        (lambda _: httpx.Response(502), "answered 502"),
        (
            lambda r: (_ for _ in ()).throw(httpx.ConnectTimeout("slow", request=r)),
            "no answer in 4 s",
        ),
        (
            lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused", request=r)),
            "could not connect",
        ),
        (
            lambda r: (_ for _ in ()).throw(
                httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]", request=r)
            ),
            "certificate error",
        ),
        (
            lambda r: (_ for _ in ()).throw(httpx.RemoteProtocolError("bad", request=r)),
            "request failed",
        ),
    ],
)
def test_answer(respond: object, problem: str | None) -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))  # type: ignore[arg-type]  # a lambda per case
    assert asyncio.run(answer(client, "https://web.example.net")) == problem


def test_checksum() -> None:
    assert checker.checksum(b"\x08\x00\x00\x00\x00\x00\x00\x01") == 0xF7FE
    assert checker.checksum(b"\xff") == 0x00FF


def test_ping_the_loopback() -> None:
    assert checker.ping("127.0.0.1", 2) is True


def test_ping_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class Silent:
        def __enter__(self) -> "Silent":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def settimeout(self, _: float) -> None:
            return None

        def sendto(self, *_: object) -> None:
            raise TimeoutError

    monkeypatch.setattr(socket, "socket", lambda *_: Silent())
    assert checker.ping("192.0.2.1", 0.1) is False


def test_ping_refused_by_the_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> socket.socket:
        raise PermissionError

    monkeypatch.setattr(socket, "socket", refuse)
    assert checker.ping("192.0.2.1", 0.1) is None


@pytest.mark.parametrize(
    ("results", "problem"),
    [
        ({"a": False, "b": True}, None),
        ({"a": None, "b": None}, None),
        ({"a": False, "b": None}, "not answering ping"),
        ({"a": False}, "not answering ping"),
    ],
)
def test_reach(results: dict[str, bool | None], problem: str | None) -> None:
    assert asyncio.run(reach(tuple(results), lambda a, _: results[a])) == problem


def test_prober() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    probe = checker.prober(client, lambda *_: False)
    assert asyncio.run(probe(Target(service("a"), url="https://a.example.net"))) == "answered 503"
    assert asyncio.run(probe(Target(host("b"), addresses=("x",)))) == "not answering ping"


class Script:
    """Probe answers by subject, consumed in order; a missing subject answers."""

    def __init__(self, answers: dict[str, list[str | None]]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    async def __call__(self, target: Target) -> str | None:
        self.asked.append(target.subject)
        queue = self.answers.get(target.subject, [])
        return queue.pop(0) if queue else None


def times() -> Iterator[datetime]:
    start = datetime(2026, 10, 26, 14, 0, tzinfo=UTC)
    for step in range(100):
        yield start + timedelta(seconds=15 * step)


def test_sweep_needs_two_failures() -> None:
    watch, clock = Watch(), times()
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    listed = [Target(service("a")), Target(service("b")), Target(service("c"))]
    script = Script({service("a"): ["answered 502", "answered 502"], service("b"): ["blip", None]})
    run = Checker(watch, lambda: listed, script, lambda: next(clock), sleep)
    asyncio.run(run.sweep())
    assert slept == [checker.RECHECK_SECONDS]
    assert script.asked == [service("a"), service("b"), service("c"), service("a"), service("b")]
    first = datetime(2026, 10, 26, 14, 0, tzinfo=UTC)
    assert watch.worst(service("a")) == Finding("fail", "answered 502", first)
    assert watch.worst(service("b")) is None

    script.answers = {service("a"): ["could not connect", "could not connect"]}
    asyncio.run(run.sweep())
    assert watch.worst(service("a")) == Finding("fail", "could not connect", first)

    asyncio.run(run.sweep())
    assert watch.worst(service("a")) is None
    assert slept == [checker.RECHECK_SECONDS] * 2


def test_one_slow_check_does_not_hold_the_others() -> None:
    async def probe(target: Target) -> str | None:
        if target.subject == service("slow"):
            await asyncio.sleep(0.2)
        return None

    listed = [Target(service("slow"))] + [Target(service(str(n))) for n in range(20)]
    run = Checker(Watch(), lambda: listed, probe)

    async def timed() -> float:
        loop = asyncio.get_running_loop()
        began = loop.time()
        await run.sweep()
        return loop.time() - began

    assert asyncio.run(timed()) < 0.4
