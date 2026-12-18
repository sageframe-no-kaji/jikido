"""`page.yaml`: how the page looks. Header, links, the grid of group panes, bookmarks.

The file is edited by hand until edit mode exists, so a bad edit must not take the page down.
`PageStore` keeps the last good parse and reports what is wrong with the current file.
"""

import re
from collections.abc import Sequence
from datetime import time
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
ICON = re.compile(r"^[A-Za-z0-9][\w.-]*$")
IMAGE_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico")
REFUSED_SCHEMES = frozenset({"javascript", "data", "vbscript"})


class Strict(BaseModel):
    """Unknown fields are refused, so a typo in a hand edit is reported, not ignored."""

    model_config = ConfigDict(extra="forbid")


class Header(Strict):
    name: str | None = None
    logo: str | None = None
    calendar: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    units: Literal["metric", "imperial"] = "metric"
    timezone: str = "UTC"
    messages: bool = True
    message_every: int = Field(default=1440, ge=1)  # minutes; 1440 is once a day

    @field_validator("timezone")
    @classmethod
    def known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown time zone {value!r}") from exc
        return value

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


LIST_KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
REPORTER = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class Lists(Strict):
    """The lists in tasks.md: when the daily reset runs, on the page's clock, and which
    reporters' reports add generated items to which list."""

    reset: str = "04:00"
    reporters: dict[str, list[str]] = {}

    @field_validator("reporters")
    @classmethod
    def named(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        for key, names in value.items():
            if not LIST_KEY.fullmatch(key):
                raise ValueError(f"{key!r} is not a list key, such as sageframe-next")
            if not names:
                raise ValueError(f"{key} names no reporter")
            for name in names:
                if not REPORTER.fullmatch(name):
                    raise ValueError(f"{name!r} is not a reporter name")
            if len(set(names)) != len(names):
                raise ValueError(f"{key} names a reporter more than once")
        return value

    @field_validator("reset", mode="before")
    @classmethod
    def unquoted(cls, value: object) -> object:
        """YAML 1.1 reads an unquoted `14:30` as the base-60 number 870; read it back."""
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1440:
            return f"{value // 60:02d}:{value % 60:02d}"
        return value

    @field_validator("reset")
    @classmethod
    def clock_time(cls, value: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError(f"reset is a time as HH:MM, not {value!r}")
        return value

    @property
    def at(self) -> time:
        hour, minute = self.reset.split(":")
        return time(int(hour), int(minute))


class Links(Strict):
    domain: str | None = None
    pattern: str = "https://{name}.{domain}"
    search: str | None = None

    @field_validator("pattern")
    @classmethod
    def names_the_service(cls, value: str) -> str:
        if "{name}" not in value:
            raise ValueError("pattern must contain {name}")
        return value

    @field_validator("search")
    @classmethod
    def takes_a_query(cls, value: str | None) -> str | None:
        if value is not None and "{query}" not in value:
            raise ValueError("search must contain {query}")
        return value


def link(value: str) -> str:
    """A URL as written by hand: `example.com/x` gains https://; script schemes are refused."""
    value = value.strip()
    match = SCHEME.match(value)
    if match is None:
        return f"https://{value}"
    if match.group(0)[:-1].lower() in REFUSED_SCHEMES:
        raise ValueError(f"refused URL scheme in {value!r}")
    return value


Url = Annotated[str, AfterValidator(link)]


def icon_name(value: str) -> str:
    """An MDI name (`bookshelf`) or a file in the data folder's icons/ (`paperless.svg`)."""
    if not ICON.match(value):
        raise ValueError(f"not an icon name: {value!r}")
    return value


Icon = Annotated[str, AfterValidator(icon_name)]


class Bookmark(Strict):
    title: str
    url: Url


class PageService(Strict):
    """A service defined on the page, for anyone with no inventory to push."""

    title: str
    url: Url
    host: str | None = None
    check: bool = True


class PageHost(Strict):
    """A machine to ping, declared on the page, for anyone with no inventory to push."""

    addresses: list[str] = Field(min_length=1)
    check: bool = True


class Group(Strict):
    group: str
    items: list[str] = []


def widget_name(value: str) -> str:
    if value in {"act-now", "maintenance", "reports"}:
        return value
    if value.startswith("report:") and REPORTER.fullmatch(value[7:]):
        return value
    if value.startswith("list:") and LIST_KEY.fullmatch(value[5:]):
        return value
    if value.startswith("panel:") and REPORTER.fullmatch(value[6:]):
        return value
    raise ValueError(
        "widget is act-now, maintenance, reports, report:<reporter>, list:<list> or panel:<panel>"
    )


Widget = Annotated[str, AfterValidator(widget_name)]


class Widgets(Strict):
    """What sits in the columns beside the grid, top to bottom. Act-now cannot be hidden: when
    neither side names it, it heads the left. Every status widget not placed goes on the left:
    act-now, then Maintenance, then the reports. Every list not placed goes on the right, in
    the order of tasks.md, and every pushed panel not placed after them, by name."""

    left: list[Widget] = []
    right: list[Widget] = []

    @model_validator(mode="after")
    def once_each(self) -> "Widgets":
        placed = self.left + self.right
        twice = sorted({widget for widget in placed if placed.count(widget) > 1})
        if twice:
            raise ValueError(f"placed more than once: {', '.join(twice)}")
        if "reports" in placed and any(widget.startswith("report:") for widget in placed):
            raise ValueError("place reports or individual report widgets, not both")
        return self

    def sides(self, lists: Sequence[str] = (), panels: Sequence[str] = ()) -> dict[str, list[str]]:
        """Each side's widgets, top to bottom, given the keys of the lists in tasks.md and the
        names of the pushed panels."""
        left: list[str] = list(self.left)
        right: list[str] = list(self.right)
        if "act-now" not in self.left + self.right:
            left.insert(0, "act-now")
        if "maintenance" not in self.left + self.right:
            left.append("maintenance")
        if not any(widget == "reports" or widget.startswith("report:") for widget in left + right):
            left.append("reports")
        right += [f"list:{key}" for key in lists if f"list:{key}" not in self.left + self.right]
        right += [
            f"panel:{name}"
            for name in sorted(panels)
            if f"panel:{name}" not in self.left + self.right
        ]
        return {"left": left, "right": right}


class CameraFeed(Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    # Only configured stream aliases, never a source URL or a relay command.
    stream: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[\w .-]+$")]


class Cameras(Strict):
    relay: str
    feeds: list[CameraFeed] = Field(min_length=1)

    @field_validator("relay")
    @classmethod
    def base_url(cls, value: str) -> str:
        value = value.strip()
        if not re.match(r"^https?://[^/]", value, re.I) or re.search(r"[\\\s?#@]", value):
            raise ValueError("enter an HTTP or HTTPS base address without credentials or a query")
        return str(HttpUrl(value)).rstrip("/")

    @model_validator(mode="after")
    def distinct_streams(self) -> "Cameras":
        if len({feed.stream for feed in self.feeds}) != len(self.feeds):
            raise ValueError("each camera needs a different stream ID")
        return self


class Page(Strict):
    header: Header = Field(default_factory=Header)
    cameras: Cameras | None = None
    links: Links = Field(default_factory=Links)
    columns: list[list[Group]] = []
    widgets: Widgets = Field(default_factory=Widgets)
    lists: Lists = Field(default_factory=Lists)
    bookmarks: dict[str, Bookmark] = {}
    services: dict[str, PageService] = {}
    hosts: dict[str, PageHost] = {}
    titles: dict[str, str] = {}
    icons: dict[str, Icon] = {}
    notes: dict[str, str] = {}
    dismissed: list[str] = []


def parse(text: str) -> Page:
    """Parse page.yaml; raise ValueError with every problem named by its path."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"not valid YAML: {exc}") from exc
    if data is None:
        return Page()
    if not isinstance(data, dict):
        raise ValueError("must be a mapping at the top level")
    try:
        return Page.model_validate(data)
    except ValidationError as exc:
        problems = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
        ]
        raise ValueError("; ".join(problems)) from exc


class PageStore:
    """Reads page.yaml on every call; a bad file falls back to the last good parse."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._good = Page()

    def load(self) -> tuple[Page, list[str]]:
        """The page to render, and notices about the file (empty when it is fine)."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return Page(), []
        except (OSError, UnicodeDecodeError) as exc:
            return self._good, [f"page.yaml: cannot read: {exc}"]
        try:
            self._good = parse(text)
        except ValueError as exc:
            return self._good, [f"page.yaml: {exc}; showing the last good version"]
        return self._good, []
