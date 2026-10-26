"""The page: the full page at `/`, its two refreshed regions as partials, and the dataset's icons.

`?q=` runs the bar's rule on the server and redirects, so a browser's address bar can use
Jikidō as its search engine.
"""

from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from jikido import items, messages
from jikido.config import Settings
from jikido.match import resolve
from jikido.page import Header, PageStore
from jikido.weather import Weather

ICON_SUFFIXES = frozenset({".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico"})


def greeting(hour: int) -> str:
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 22:
        return "Good evening"
    return "Good night"


def make_router(
    settings: Settings,
    store: PageStore,
    weather: Weather,
    templates: Jinja2Templates,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> APIRouter:
    """Routes that read the dataset and render; nothing here writes."""
    router = APIRouter()
    icons_dir = settings.data_dir / "icons"

    def catalog() -> tuple[items.Catalog, list[str]]:
        page, notices = store.load()
        services, problems = items.load_services(settings.data_dir)
        built = items.build(page, services)
        return built, notices + problems + built.notices

    def header_context(header: Header) -> dict[str, Any]:
        now = clock().astimezone(header.zone)
        reading = weather.current
        if reading is not None and reading.where != (header.latitude, header.longitude):
            reading = None
        return {
            "header": header,
            "greeting": greeting(now.hour),
            "date": f"{now:%A}, {now.day} {now:%B} {now:%Y}",
            "time": f"{now:%H:%M}",
            "weather": reading,
            "message": messages.today(settings.data_dir, now.date()) if header.messages else None,
        }

    def grid_context(built: items.Catalog, notices: list[str]) -> dict[str, Any]:
        return {
            "columns": built.columns,
            "bar_items": [asdict(item) for item in built.launchable()],
            "notices": notices,
        }

    @router.get("/", response_class=HTMLResponse)
    def page(request: Request, q: str | None = None) -> Response:
        built, notices = catalog()
        current, _ = store.load()
        if q:
            target = resolve(built.items.values(), q, current.links.search)
            if target is not None:
                return RedirectResponse(target, status_code=302)
        context = header_context(current.header) | grid_context(built, notices)
        context |= {"query": q or "", "search": current.links.search or ""}
        return templates.TemplateResponse(request, "page.html", context)

    @router.get("/partials/header", response_class=HTMLResponse)
    def header(request: Request) -> HTMLResponse:
        current, _ = store.load()
        return templates.TemplateResponse(request, "_header.html", header_context(current.header))

    @router.get("/partials/grid", response_class=HTMLResponse)
    def grid(request: Request) -> HTMLResponse:
        built, notices = catalog()
        return templates.TemplateResponse(request, "_grid.html", grid_context(built, notices))

    @router.get("/icons/{name}")
    def icon(name: str) -> FileResponse:
        target = icons_dir / name
        if "/" in name or name.startswith(".") or target.suffix.lower() not in ICON_SUFFIXES:
            raise HTTPException(404)
        if not target.is_file():
            raise HTTPException(404)
        # An SVG opened directly runs in this origin; it may draw, never script.
        return FileResponse(target, headers={"Content-Security-Policy": "script-src 'none'"})

    return router
