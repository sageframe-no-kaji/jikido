"""The checker: the watch's built-in source. It requests every checked service the way the user
reaches it and pings every host, all at once, every 15 seconds.

Any HTTP answer below 500 is up; a 5xx, a refused connection, a certificate error or a timeout
is not. A failure is tried again 5 seconds later and only the second failure is red. A host is
up when any of its addresses answers. Findings live in memory: a restart starts `since` again.
"""

import asyncio
import contextlib
import socket
import struct
import time
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from jikido.inventory import Host, Service
from jikido.items import Item, launch_url
from jikido.page import Page
from jikido.watch import Finding, Watch, Watched, host, service

INTERVAL_SECONDS = 15.0
TIMEOUT_SECONDS = 4.0
RECHECK_SECONDS = 5.0
SOURCE = "checker"
LIVE_HOST = frozenset({None, "active"})


@dataclass(frozen=True)
class Target:
    """One check: a URL to request, or a host's addresses to ping."""

    subject: str
    url: str | None = None
    addresses: tuple[str, ...] = ()


@dataclass(frozen=True)
class Checked:
    """A service the checker covers, by its own URL, by its host, or by both."""

    url: str | None
    host: str | None
    container: str | None


def pinged(hosts: Mapping[str, Host]) -> dict[str, tuple[str, ...]]:
    """Hosts to ping, with their addresses: live hosts with at least one address, except those
    marked `check: false`, such as a laptop that sleeps."""
    found: dict[str, tuple[str, ...]] = {}
    for name, entry in hosts.items():
        addresses = tuple(a for a in (entry.network.ip_lan, entry.network.ip_tailscale) if a)
        if entry.check and entry.status in LIVE_HOST and addresses:
            found[name] = addresses
    return found


def checked(page: Page, services: Mapping[str, Service]) -> dict[str, Checked]:
    """Every service with `check: true`. A page entry wins a key it shares with the inventory."""
    found: dict[str, Checked] = {}
    for key, entry in services.items():
        if key in page.bookmarks or key in page.services:
            continue
        if entry.check and entry.status == "active":
            found[key] = Checked(launch_url(entry, page.links), entry.host, entry.container)
    for key, own in page.services.items():
        if own.check:
            found[key] = Checked(own.url, own.host, None)
    return found


def targets(page: Page, services: Mapping[str, Service], hosts: Mapping[str, Host]) -> list[Target]:
    """What one sweep checks."""
    found = [
        Target(service(key), url=entry.url)
        for key, entry in checked(page, services).items()
        if entry.url is not None
    ]
    found += [Target(host(name), addresses=a) for name, a in pinged(hosts).items()]
    return found


def watched(
    page: Page,
    services: Mapping[str, Service],
    hosts: Mapping[str, Host],
    items: Mapping[str, Item],
) -> dict[str, Watched]:
    """The page items something looks at, with where to look when they are red."""
    live = pinged(hosts)
    found: dict[str, Watched] = {}
    for key, entry in checked(page, services).items():
        on_pinged = entry.host in live
        if (entry.url is None and not on_pinged) or key not in items:
            continue
        note = page.notes.get(key)
        where = note or " · ".join(
            part
            for part in (
                f"on {entry.host}" if entry.host else "",
                f"container {entry.container}" if entry.container else "",
            )
            if part
        )
        found[key] = Watched(key, items[key].title, entry.host if on_pinged else None, where)
    return found


async def answer(client: httpx.AsyncClient, url: str) -> str | None:
    """None when the URL answers below 500; otherwise what went wrong."""
    try:
        async with client.stream(
            "GET", url, timeout=TIMEOUT_SECONDS, follow_redirects=False
        ) as response:
            if response.status_code >= 500:
                return f"answered {response.status_code}"
            return None
    except httpx.TimeoutException:
        return f"no answer in {TIMEOUT_SECONDS:g} s"
    except httpx.ConnectError as exc:
        return "certificate error" if "CERTIFICATE" in str(exc).upper() else "could not connect"
    except httpx.HTTPError:
        return "request failed"


def checksum(data: bytes) -> int:
    """The internet checksum (RFC 1071)."""
    if len(data) % 2:
        data += b"\0"
    total = sum(int(word) for word in struct.unpack(f"!{len(data) // 2}H", data))
    total = (total >> 16) + (total & 0xFFFF)
    total += total >> 16
    return ~total & 0xFFFF


ECHO = b"jikido"
REQUEST = struct.pack("!BBHHH", 8, 0, checksum(struct.pack("!BBHHH", 8, 0, 0, 0, 1) + ECHO), 0, 1)
REQUEST += ECHO


def ping(address: str, timeout: float) -> bool | None:
    """One ICMP echo over an unprivileged socket: True if anything answers in time, None
    where the platform refuses the socket, so a host is never red for want of a ping."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
    except OSError:
        return None
    with sock:
        sock.settimeout(timeout)
        try:
            sock.sendto(REQUEST, (address, 0))
            sock.recv(1024)
        except OSError:
            return False
    return True


Ping = Callable[[str, float], bool | None]
Probe = Callable[[Target], Coroutine[Any, Any, str | None]]


async def reach(addresses: tuple[str, ...], ping: Ping) -> str | None:
    """None when any address answers, or when none could be pinged at all."""
    results = await asyncio.gather(
        *(asyncio.to_thread(ping, address, TIMEOUT_SECONDS) for address in addresses)
    )
    if True in results or all(result is None for result in results):
        return None
    return "not answering ping"


def prober(client: httpx.AsyncClient, ping: Ping = ping) -> Probe:
    async def probe(target: Target) -> str | None:
        if target.url is not None:
            return await answer(client, target.url)
        return await reach(target.addresses, ping)

    return probe


class Checker:
    """Sweeps every target at once and publishes the failures that held on a second look."""

    def __init__(
        self,
        watch: Watch,
        load: Callable[[], list[Target]],
        probe: Probe,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.watch = watch
        self.load = load
        self.probe = probe
        self.clock = clock
        self.sleep = sleep
        self._since: dict[str, datetime] = {}

    async def sweep(self) -> None:
        listed = self.load()
        started = self.clock()
        first = await asyncio.gather(*(self.probe(target) for target in listed))
        failed = [target for target, problem in zip(listed, first, strict=True) if problem]
        findings: dict[str, Finding] = {}
        if failed:
            await self.sleep(RECHECK_SECONDS)
            second = await asyncio.gather(*(self.probe(target) for target in failed))
            for target, problem in zip(failed, second, strict=True):
                if problem:
                    since = self._since.get(target.subject, started)
                    findings[target.subject] = Finding("fail", problem, since)
        self._since = {subject: finding.since for subject, finding in findings.items()}
        self.watch.publish(SOURCE, findings)

    async def run(self) -> None:  # pragma: no cover - an endless loop; sweep() is tested
        while True:
            began = time.monotonic()
            with contextlib.suppress(Exception):
                await self.sweep()
            await asyncio.sleep(max(0.0, INTERVAL_SECONDS - (time.monotonic() - began)))
