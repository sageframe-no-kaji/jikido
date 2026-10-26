"""The page: the full page at `/`, its two refreshed regions as partials, the dataset's icons,
and the page's writes to page.yaml behind the edit session.

`?q=` runs the bar's rule on the server and redirects, so a browser's address bar can use
Jikidō as its search engine.
"""

import asyncio
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from jikido import docs, items, messages, pagefile, session
from jikido.config import Settings
from jikido.match import resolve
from jikido.page import Header, PageStore
from jikido.weather import Weather

ICON_SUFFIXES = frozenset({".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico"})
WRONG_PASSWORD_DELAY = 1.0


class SignIn(BaseModel):
    password: str


class Edit(BaseModel):
    """One edit from the page; which fields matter depends on the operation."""

    version: str
    key: str = ""
    title: str = ""
    col: int = 0
    index: int = 0
    pos: int = 0
    from_col: int = 0
    from_index: int = 0
    from_pos: int = 0
    to_col: int = 0
    to_index: int = 0
    to_pos: int = 0


OPERATIONS: dict[str, Callable[[Edit], pagefile.Operation]] = {
    "move-pane": lambda e: pagefile.move_pane(e.from_col, e.from_index, e.to_col, e.to_index),
    "move-item": lambda e: pagefile.move_item(
        e.key, e.from_col, e.from_index, e.from_pos, e.to_col, e.to_index, e.to_pos
    ),
    "remove-item": lambda e: pagefile.remove_item(e.key, e.col, e.index, e.pos),
    "add-group": lambda e: pagefile.add_group(e.col, e.title),
    "rename-group": lambda e: pagefile.rename_group(e.col, e.index, e.title),
    "remove-group": lambda e: pagefile.remove_group(e.col, e.index),
}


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
    page_path = settings.data_dir / "page.yaml"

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

    def grid_context(
        built: items.Catalog, notices: list[str], editing: bool = False
    ) -> dict[str, Any]:
        return {
            "columns": built.columns,
            "bar_items": [asdict(item) for item in built.launchable()],
            "notices": notices,
            "editing": editing,
            "version": pagefile.current_version(page_path),
        }

    def render_grid(request: Request, editing: bool, extra: list[str] | None = None) -> Response:
        built, notices = catalog()
        context = grid_context(built, (extra or []) + notices, editing)
        return templates.TemplateResponse(request, "_grid.html", context)

    @router.get("/", response_class=HTMLResponse)
    def page(request: Request, q: str | None = None) -> Response:
        built, notices = catalog()
        current, _ = store.load()
        if q:
            target = resolve(built.items.values(), q, current.links.search)
            if target is not None:
                return RedirectResponse(target, status_code=302)
        context = header_context(current.header) | grid_context(built, notices)
        context |= {
            "query": q or "",
            "search": current.links.search or "",
            "infra_pages": docs.pages(settings.data_dir / "docs"),
            "signed_in": session.signed_in(settings, request),
            "editable": settings.edit_password is not None,
        }
        return templates.TemplateResponse(request, "page.html", context)

    @router.get("/partials/header", response_class=HTMLResponse)
    def header(request: Request) -> HTMLResponse:
        current, _ = store.load()
        return templates.TemplateResponse(request, "_header.html", header_context(current.header))

    @router.get("/partials/grid", response_class=HTMLResponse)
    def grid(request: Request, edit: bool = False) -> Response:
        return render_grid(request, edit and session.signed_in(settings, request))

    @router.post("/session", status_code=204)
    async def sign_in(body: SignIn, request: Request) -> Response:
        if settings.edit_password is None:
            raise HTTPException(503, "editing is off: JIKIDO_EDIT_PASSWORD is not set")
        if not session.password_matches(settings, body.password):
            await asyncio.sleep(WRONG_PASSWORD_DELAY)
            raise HTTPException(401, "wrong password")
        response = Response(status_code=204)
        session.sign_in(settings, request, response)
        return response

    @router.delete("/session", status_code=204)
    def sign_out() -> Response:
        response = Response(status_code=204)
        session.sign_out(response)
        return response

    @router.post("/edit/{operation}", response_class=HTMLResponse)
    def edit(operation: str, body: Edit, request: Request) -> Response:
        if not session.signed_in(settings, request):
            raise HTTPException(401, "sign in to edit")
        make = OPERATIONS.get(operation)
        if make is None:
            raise HTTPException(404)
        try:
            pagefile.apply(page_path, body.version, make(body))
        except pagefile.StaleError:
            return render_grid(
                request, True, ["page.yaml changed since the page read it; reloaded"]
            )
        except pagefile.EditError as exc:
            return render_grid(request, True, [str(exc)])
        return render_grid(request, True)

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
