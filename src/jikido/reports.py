"""Validated current reports, persisted with server receipt times inside the dataset."""

import contextlib
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from jikido.storage import write_atomic
from jikido.watch import Finding, State

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_REPORT_BYTES = 1024 * 1024


def web_link(value: str | None) -> str | None:
    """An absolute http or https URL with no whitespace, or nothing."""
    if value is not None:
        try:
            parsed = urlsplit(value)
            valid = parsed.scheme in {"http", "https"} and parsed.hostname
        except ValueError as exc:
            raise ValueError("link must be an absolute http or https URL") from exc
        if not valid or any(char.isspace() for char in value):
            raise ValueError("link must be an absolute http or https URL")
    return value


class Entry(BaseModel):
    """One subject's current condition; non-ok entries name a problem and an action."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subject: str = Field(min_length=1, max_length=256)
    state: State
    problem: str = Field(default="", max_length=2000)
    action: str = Field(default="", max_length=2000)
    link: str | None = Field(default=None, max_length=2048)

    @field_validator("subject")
    @classmethod
    def named_subject(cls, value: str) -> str:
        namespace, separator, key = value.partition(":")
        if (
            not separator
            or not re.fullmatch(r"[a-z][a-z0-9_-]*", namespace)
            or not key.strip()
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
        ):
            raise ValueError("subject is a namespace and key, such as host:box or backup:home")
        if namespace in {"reporter", "panel"}:
            raise ValueError(f"{namespace} subjects are reserved for silence detection")
        return value

    @field_validator("link")
    @classmethod
    def web_link(cls, value: str | None) -> str | None:
        return web_link(value)

    @model_validator(mode="after")
    def explains_problem(self) -> "Entry":
        if self.state != "ok" and (not self.problem or not self.action):
            raise ValueError("warn and fail entries need a problem and an action")
        return self


class Report(BaseModel):
    """The push document. Receipt and condition times are owned by Jikidō."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reporter: str = Field(pattern=NAME.pattern)
    expected_every: int = Field(strict=True, ge=1, le=31 * 24 * 60 * 60)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    entries: list[Entry] = Field(max_length=1000)

    @model_validator(mode="after")
    def once_each(self) -> "Report":
        subjects = [entry.subject for entry in self.entries]
        if len(set(subjects)) != len(subjects):
            raise ValueError("a subject may appear only once in a report")
        return self


class Saved(BaseModel):
    """One last-good report and the server times needed after a restart."""

    model_config = ConfigDict(extra="forbid")
    report: Report
    received: AwareDatetime
    since: dict[str, AwareDatetime]

    @model_validator(mode="after")
    def condition_times(self) -> "Saved":
        if set(self.since) != {entry.subject for entry in self.report.entries}:
            raise ValueError("condition times must match the report's subjects")
        if any(at > self.received for at in self.since.values()):
            raise ValueError("condition times cannot be after receipt")
        return self

    def findings(self, now: datetime) -> dict[str, Finding]:
        found = {
            entry.subject: Finding(
                entry.state, entry.problem, self.since[entry.subject], entry.action, entry.link
            )
            for entry in self.report.entries
        }
        if now - self.received > timedelta(seconds=2 * self.report.expected_every):
            found[f"reporter:{self.report.reporter}"] = Finding(
                "warn", "no report received", self.received, "check the reporter and its schedule"
            )
        return found


def generated(reports: list[Saved], names: list[str]) -> list[str]:
    """A list's generated items: the action of every ok entry that has one, from each named
    reporter in the order named, each in its report's order. Non-ok entries belong to act-now
    and Maintenance, so they are not items too."""
    by_name = {saved.report.reporter: saved for saved in reports}
    return [
        entry.action
        for name in names
        if name in by_name
        for entry in by_name[name].report.entries
        if entry.state == "ok" and entry.action
    ]


class ReportStore:
    """Each reporter replaces one file atomically; invalid pushes never reach this writer."""

    def __init__(self, data_dir: Path) -> None:
        self.directory = data_dir / "reports"

    def read(self, name: str) -> Saved:
        if not NAME.fullmatch(name):
            raise ValueError("invalid reporter name")
        saved = Saved.model_validate_json((self.directory / f"{name}.json").read_bytes())
        if saved.report.reporter != name:
            raise ValueError("stored reporter does not match its filename")
        return saved

    def save(self, report: Report, received: datetime) -> Saved:
        """Keep since for an unchanged condition; a changed state or problem starts it anew."""
        previous: Saved | None = None
        with contextlib.suppress(OSError, ValueError):
            previous = self.read(report.reporter)
        old = {entry.subject: entry for entry in previous.report.entries} if previous else {}
        since = {
            entry.subject: (
                previous.since[entry.subject]
                if previous
                and previous.received <= received
                and (prior := old.get(entry.subject)) is not None
                and (prior.state, prior.problem) == (entry.state, entry.problem)
                else received
            )
            for entry in report.entries
        }
        saved = Saved(report=report, received=received, since=since)
        write_atomic(self.directory / f"{report.reporter}.json", saved.model_dump_json().encode())
        return saved

    def load(self) -> tuple[list[Saved], list[str]]:
        """Read the current dataset, including immediately after application startup."""
        reports: list[Saved] = []
        notices: list[str] = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                reports.append(self.read(path.stem))
            except (OSError, ValueError):
                notices.append(f"reports/{path.name}: cannot read a valid report; push it again")
        return reports, notices
