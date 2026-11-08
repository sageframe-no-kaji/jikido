"""The watch: every source's current findings, layered into one picture of what is wrong.

A source publishes its whole set of findings each time it looks, replacing the last; nothing
here depends on having seen an event. A subject is `service:<key>` or `host:<name>`, and the
picture takes the worst state any source gives it. A host that fails turns everything on it red;
a host's warning stays on the host's own line. Red services on a host that is up, failing with
the same problem, share one line.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

State = Literal["ok", "warn", "fail"]
RANK: dict[State, int] = {"ok": 0, "warn": 1, "fail": 2}


@dataclass(frozen=True)
class Finding:
    state: State
    problem: str
    since: datetime
    action: str = ""
    link: str | None = None


@dataclass(frozen=True)
class Watched:
    """A page item something looks at: its own service subject, its host's, or both."""

    key: str
    title: str
    host: str | None
    where: str


@dataclass(frozen=True)
class Line:
    """One line in act-now, Maintenance or a report widget; subject and state let a yellow
    line be dismissed. A shared problem's line holds the lines it stands for."""

    title: str
    problem: str
    since: datetime
    where: str
    link: str | None = None
    subject: str = ""
    state: State = "fail"
    members: tuple["Line", ...] = ()


@dataclass(frozen=True)
class Picture:
    states: dict[str, State]
    act_now: list[Line]
    maintenance: list[Line] = field(default_factory=list)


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

    def copy(self) -> "Watch":
        """A render's snapshot; report layers never mutate the running checker's watch."""
        copied = Watch()
        copied._layers = self._layers.copy()
        return copied

    def quiet(self, dismissed: Collection[tuple[str, str]]) -> "Watch":
        """A copy without the warnings dismissed by (subject, problem); red is never dropped."""
        quieted = Watch()
        quieted._layers = {
            source: {
                subject: finding
                for subject, finding in layer.items()
                if finding.state != "warn" or (subject, finding.problem) not in dismissed
            }
            for source, layer in self._layers.items()
        }
        return quieted

    def subjects(self) -> set[str]:
        return {subject for layer in self._layers.values() for subject in layer}

    def worst(self, subject: str) -> Finding | None:
        """The worst finding any source has for the subject; the earliest wins a tie."""
        found = [layer[subject] for layer in self._layers.values() if subject in layer]
        worst = min(found, key=lambda f: (-RANK[f.state], f.since), default=None)
        if worst and not worst.action:
            detail = min(
                (f for f in found if f.state == worst.state and f.action),
                key=lambda f: f.since,
                default=None,
            )
            if detail:
                return replace(worst, action=detail.action, link=detail.link)
        return worst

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
        that is down takes one line for itself and turns everything on it red. A host's
        warning is its own Maintenance line and leaves its services' states alone. Two or more
        red services on one host that is up, with the same problem text, share one line."""
        down = self.failing_hosts()
        states: dict[str, State] = {}
        red: list[Line] = []
        yellow: list[Line] = []
        on_host: dict[str, int] = {}
        shared: dict[tuple[str, str], list[Line]] = {}
        for key, item in watched.items():
            if item.host is not None:
                on_host[item.host] = on_host.get(item.host, 0) + 1
            if item.host is not None and item.host in down:
                states[key] = "fail"
                continue
            own = self.worst(service(key))
            states[key] = own.state if own else "ok"
        for subject in self.subjects():
            finding = self.worst(subject)
            if finding is None or finding.state == "ok":
                continue
            namespace, _, key = subject.partition(":")
            subject_item = watched.get(key) if namespace == "service" else None
            if subject_item and subject_item.host in down:
                continue
            title = subject_item.title if subject_item else key
            where = subject_item.where if subject_item else ""
            if namespace == "host":
                count = on_host.get(key, 0)
                where = f"{count} service{'s' if count != 1 else ''} on it" if count else ""
            line = Line(
                title,
                finding.problem,
                finding.since,
                finding.action or where,
                finding.link,
                subject,
                finding.state,
            )
            if finding.state != "fail":
                yellow.append(line)
            elif subject_item and subject_item.host is not None and namespace == "service":
                shared.setdefault((subject_item.host, finding.problem), []).append(line)
            else:
                red.append(line)
        for (name, problem), lines in shared.items():
            red += [grouped(name, problem, lines)] if len(lines) > 1 else lines
        for lines in (red, yellow):
            lines.sort(key=lambda line: (line.since, line.title.lower()))
        return Picture(states, red, yellow)


def grouped(name: str, problem: str, lines: list[Line]) -> Line:
    """One line for services on one host failing the same way: the host, the count and the
    problem, since the earliest, and every member by title. Members' notes and links differ,
    so the line carries none."""
    members = tuple(sorted(lines, key=lambda line: line.title.lower()))
    return Line(
        name,
        f"{len(members)} services {problem}",
        min(line.since for line in members),
        ", ".join(line.title for line in members),
        subject=host(name),
        members=members,
    )
