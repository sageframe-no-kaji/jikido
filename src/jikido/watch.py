"""The watch: every source's current findings, layered into one picture of what is wrong.

A source publishes its whole set of findings each time it looks, replacing the last; nothing
here depends on having seen an event. A subject is `service:<key>` or `host:<name>`, and the
picture takes the worst state any source gives it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

State = Literal["ok", "warn", "fail"]
RANK: dict[State, int] = {"ok": 0, "warn": 1, "fail": 2}


@dataclass(frozen=True)
class Finding:
    state: State
    problem: str
    since: datetime


@dataclass(frozen=True)
class Watched:
    """A page item something looks at: its own service subject, its host's, or both."""

    key: str
    title: str
    host: str | None
    where: str


@dataclass(frozen=True)
class Line:
    """One act-now line."""

    title: str
    problem: str
    since: datetime
    where: str


@dataclass(frozen=True)
class Picture:
    states: dict[str, State]
    act_now: list[Line]


def service(key: str) -> str:
    return f"service:{key}"


def host(name: str) -> str:
    return f"host:{name}"


class Watch:
    """The latest findings of every source, by source."""

    def __init__(self) -> None:
        self._layers: dict[str, dict[str, Finding]] = {}

    def publish(self, source: str, findings: Mapping[str, Finding]) -> None:
        self._layers[source] = dict(findings)

    def worst(self, subject: str) -> Finding | None:
        """The worst finding any source has for the subject; the earliest wins a tie."""
        found = [layer[subject] for layer in self._layers.values() if subject in layer]
        return min(found, key=lambda f: (-RANK[f.state], f.since), default=None)

    def failing_hosts(self) -> dict[str, Finding]:
        """Every host some source says is down, with its worst finding."""
        names = {
            subject.removeprefix("host:")
            for layer in self._layers.values()
            for subject, finding in layer.items()
            if subject.startswith("host:") and finding.state == "fail"
        }
        return {name: found for name in sorted(names) if (found := self.worst(host(name)))}

    def picture(self, watched: Mapping[str, Watched]) -> Picture:
        """Each watched item's state, and act-now: one line per red item, except that a host
        that is down takes one line for itself and turns everything on it red."""
        down = self.failing_hosts()
        states: dict[str, State] = {}
        lines: list[Line] = []
        on_host: dict[str, int] = {}
        for key, item in watched.items():
            if item.host is not None and item.host in down:
                states[key] = "fail"
                on_host[item.host] = on_host.get(item.host, 0) + 1
                continue
            own = self.worst(service(key))
            states[key] = own.state if own else "ok"
            if own and own.state == "fail":
                lines.append(Line(item.title, own.problem, own.since, item.where))
        for name, finding in down.items():
            count = on_host.get(name, 0)
            where = f"{count} service{'s' if count != 1 else ''} on it" if count else ""
            lines.append(Line(name, finding.problem, finding.since, where))
        lines.sort(key=lambda line: (line.since, line.title.lower()))
        return Picture(states, lines)
