"""The page: the full page at `/`, its refreshed regions as partials, the devices page, the
lists page and `tasks.md`, the dataset's icons, and the page's writes behind the edit session,
which include the pages uploaded from the menu and the panel lines hidden in edit mode.

`?q=` runs the bar's rule on the server and redirects, so a browser's address bar can use
Jikidō as its search engine. A list widget's item actions post to `/lists/item/<action>` and
get their side column back.
"""

import asyncio
from collections.abc import Callable, Collection
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import PurePath
from typing import Any, Literal
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ValidationError

from jikido import checker, docs, icons, items, lists, messages, pagefile, panels, session, snooze
from jikido.config import Settings
from jikido.match import resolve
from jikido.page import IMAGE_SUFFIXES, Cameras, Header, Page, PageStore
from jikido.reports import ReportStore, generated
from jikido.watch import Line, Watch, Watched, host, service
from jikido.weather import Weather

ICON_SUFFIXES = frozenset(IMAGE_SUFFIXES)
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
    url: str = ""
    icon: str = ""
    note: str | None = None


class HeaderEdit(BaseModel):
    """The settings dialog's header fields; an empty one falls back to its default."""

    version: str
    name: str = ""
    calendar: str = ""
    timezone: str = ""
    latitude: float | None = None
    longitude: float | None = None
    units: str = ""
    messages: bool = True
    message_every: int | None = None
    cameras: Cameras | None = None


class LogoEdit(BaseModel):
    """The header's logo from the settings dialog: a file in icons/, or empty for none."""

    version: str
    logo: str = ""


class MessagesEdit(BaseModel):
    messages_version: str
    text: str


class ListAction(BaseModel):
    """One change to one item from a list widget: the fingerprint of the file the widget read,
    the side it sits on, and the item's address; which other fields matter depends on the
    action."""

    fingerprint: str
    side: Literal["left", "right"] = "right"
    key: str
    pos: int = 0
    sub: int | None = None
    text: str | None = None
    done: bool = True
    to: int = 0
    under: bool = False


LIST_ACTIONS = frozenset({"add", "tick", "edit", "delete", "move", "indent", "outdent", "new-list"})


def list_change(action: str, body: ListAction, moved: list[str]) -> lists.Change:
    """The change an item action makes. An indent or outdent puts the item's new address in
    moved, so the page can reopen its field there; a new list puts its key."""

    def indent(tasks: lists.Tasks) -> str:
        parent = lists.under(tasks, body.key, body.pos)
        after = lists.indent(tasks, body.key, body.pos, body.text)
        moved.append(f"{parent}:{len(lists.find(tasks, body.key).items[parent].subs)}")
        return after

    def outdent(tasks: lists.Tasks) -> str:
        if body.sub is None:
            raise pagefile.EditError("this item is already at the top level")
        after = lists.outdent(tasks, body.key, body.pos, body.sub, body.text)
        moved.append(f"{body.pos + 1}")
        return after

    def new_list(tasks: lists.Tasks) -> str:
        after = lists.new_list(tasks, body.text or "")
        moved.append(lists.parse(after).lists[-1].key)
        return after

    changes: dict[str, lists.Change] = {
        "add": lambda t: lists.add(t, body.key, body.text or "", body.under),
        "tick": lambda t: lists.tick(t, body.key, body.pos, body.sub, body.done),
        "edit": lambda t: lists.edit(t, body.key, body.pos, body.sub, body.text or ""),
        "delete": lambda t: lists.delete(t, body.key, body.pos, body.sub),
        "move": lambda t: lists.move(t, body.key, body.pos, body.sub, body.to),
        "indent": indent,
        "outdent": outdent,
        "new-list": new_list,
    }
    return changes[action]


# Each operation is built from the edit and the keys already taken by any item.
OPERATIONS: dict[str, Callable[[Edit, Collection[str]], pagefile.Operation]] = {
    "move-pane": lambda e, _: pagefile.move_pane(e.from_col, e.from_index, e.to_col, e.to_index),
    "move-item": lambda e, _: pagefile.move_item(
        e.key, e.from_col, e.from_index, e.from_pos, e.to_col, e.to_index, e.to_pos
    ),
    "remove-item": lambda e, _: pagefile.remove_item(e.key, e.col, e.index, e.pos),
    "add-group": lambda e, _: pagefile.add_group(e.col, e.title),
    "rename-group": lambda e, _: pagefile.rename_group(e.col, e.index, e.title),
    "remove-group": lambda e, _: pagefile.remove_group(e.col, e.index),
    "add-item": lambda e, _: pagefile.add_item(e.key, e.col, e.index),
    "add-link": lambda e, taken: pagefile.add_link(e.title, e.url, e.col, e.index, taken),
    "edit-item": lambda e, _: pagefile.edit_item(e.key, e.title, e.url, e.note),
    "delete-link": lambda e, _: pagefile.delete_link(e.key),
    "set-icon": lambda e, _: pagefile.set_icon(e.key, e.icon),
    "dismiss": lambda e, _: pagefile.dismiss(e.key),
}


def kind(page: Page, key: str, known: Collection[str]) -> str:
    """Where an item's title and URL live: a bookmark, a page service, the inventory, or nowhere."""
    if key in page.bookmarks:
        return "bookmark"
    if key in page.services:
        return "service"
    return "inventory" if key in known else "unknown"


def greeting(hour: int) -> str:
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 22:
        return "Good evening"
    return "Good night"


def whole(value: str | None) -> int:
    """A query value as a whole number: ASCII digits, at most 100 of them, else 0. The cap keeps
    Python's limit on long integer strings out of reach; anything under it only wraps round."""
    if value is None or not value.isascii() or not value.isdigit() or len(value) > 100:
        return 0
    return int(value)


def make_router(
    settings: Settings,
    store: PageStore,
    weather: Weather,
    templates: Jinja2Templates,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    watch: Watch | None = None,
    tasks: lists.ListsFile | None = None,
) -> APIRouter:
    """Routes that read the dataset and render; nothing here writes."""
    router = APIRouter()
    icons_dir = settings.data_dir / "icons"
    docs_dir = settings.data_dir / "docs"
    page_path = settings.data_dir / "page.yaml"

    watch = watch or Watch()
    tasks = tasks or lists.ListsFile(settings.data_dir)
    report_store = ReportStore(settings.data_dir)
    panel_store = panels.PanelStore(settings.data_dir)

    def catalog() -> tuple[items.Catalog, list[str]]:
        page, notices = store.load()
        services, problems = items.load_services(settings.data_dir)
        _, host_notices = items.load_all_hosts(settings.data_dir, page)
        files, mdi = icons.own(icons_dir), icons.mdi_names()
        built = items.build(
            page, services, lambda key, title: icons.default(key, title, files, mdi)
        )
        _, report_notices = report_store.load()
        _, panel_notices = panel_store.load()
        _, hidden_notices = panels.hidden(settings.data_dir)
        _, device_notices = items.load_devices(settings.data_dir)
        parsed, list_notices = tasks.load()
        if parsed is not None:  # with no file, or one that cannot be read, lists are not in use
            have = {task_list.key for task_list in parsed.lists}
            list_notices = [
                f"page.yaml: lists.reporters names {key}, which tasks.md does not have"
                for key in page.lists.reporters
                if key not in have
            ]
        return built, (
            notices
            + problems
            + host_notices
            + device_notices
            + built.notices
            + report_notices
            + panel_notices
            + hidden_notices
            + list_notices
        )

    def devices() -> list[items.DeviceEntry]:
        """Every stored device, sorted for the devices page; a bad file's notice is the grid's."""
        stored, _ = items.load_devices(settings.data_dir)
        return items.device_entries(stored)

    def everything(now: datetime) -> Watch:
        """The checker's snapshot with every saved report layered over it, and the silence of
        every panel that declares its interval, nothing dismissed."""
        saved_reports, _ = report_store.load()
        saved_panels, _ = panel_store.load()
        current = watch.copy()
        for saved in saved_reports:
            current.publish(f"report:{saved.report.reporter}", saved.findings(now))
        current.publish(
            "panels", {k: v for saved in saved_panels for k, v in saved.findings(now).items()}
        )
        return current

    def status(built: items.Catalog) -> dict[str, Any]:
        """Each watched item's state for its dot, and act-now's lines in the page's zone.
        Dismissed warnings are dropped first, so they colour nothing and show nowhere."""
        page, _ = store.load()
        services, _ = items.load_services(settings.data_dir)
        hosts, _ = items.load_all_hosts(settings.data_dir, page)
        now = clock()
        saved_reports, _ = report_store.load()
        dismissed = snooze.active(settings.data_dir, now)
        current = everything(now).quiet(dismissed)
        covered = checker.watched(page, services, hosts, built.items)
        subjects = current.subjects()
        for key, item in built.items.items():
            if key in page.bookmarks:
                continue
            on = (
                page.services[key].host
                if key in page.services
                else services[key].host
                if key in services
                else None
            )
            if service(key) in subjects or (on is not None and host(on) in subjects):
                prior = covered.get(key)
                where = page.notes.get(key) or (prior.where if prior else f"on {on}" if on else "")
                covered[key] = Watched(key, item.title, on, where)
        picture = current.picture(covered)
        zone, today = page.header.zone, now.astimezone(page.header.zone).date()

        def since(line: Line) -> str:
            at = line.since.astimezone(zone)
            return f"{at:%H:%M}" if at.date() == today else f"{at.day} {at:%b} {at:%H:%M}"

        shown = {
            (said.title, said.problem)
            for line in picture.act_now + picture.maintenance
            for said in (line, *line.members)
        }
        report_widgets = {}
        for saved in saved_reports:
            # A report pane shows what its source knows that act-now and Maintenance do not
            # already show, including resources with no launcher tile. A shared problem's line
            # is already shown when every service it stands for is.
            lines = Watch()
            lines.publish("report", saved.findings(now))
            own = lines.quiet(dismissed).picture(covered)
            entries = [
                line
                for line in own.act_now + own.maintenance
                if any((said.title, said.problem) not in shown for said in line.members or (line,))
            ]
            if entries:
                report_widgets[saved.report.reporter] = {
                    "title": saved.report.title or saved.report.reporter,
                    "lines": [(line, since(line)) for line in entries],
                }
        return {
            "states": picture.states,
            "act_now": [(line, since(line)) for line in picture.act_now],
            "maintenance": [(line, since(line)) for line in picture.maintenance],
            "report_widgets": report_widgets,
        }

    def header_context(
        header: Header, skip: str | None = None, slot: str | None = None
    ) -> dict[str, Any]:
        """The header's fields. `skip` and `slot` are what this browser sends after stepping
        on the message (ho-02.6); a `skip` that is not a whole number counts as 0."""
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
            "shown": (
                messages.current(settings.data_dir, now, header.message_every, whole(skip), slot)
                if header.messages
                else None
            ),
        }

    def grid_context(
        built: items.Catalog, notices: list[str], editing: bool = False
    ) -> dict[str, Any]:
        # The automatic shortcut has no stored position. Keep it out of drag-and-drop indices.
        first = next((group for column in built.columns for group in column), None)
        return status(built) | {
            "camera_group": first if built.cameras and not editing else None,
            "camera_link": built.cameras,
            "columns": built.columns,
            "bar_items": [asdict(item) for item in built.launchable()],
            "bar_devices": [asdict(device) for device in devices() if device.active],
            "notices": notices,
            "editing": editing,
            "version": pagefile.current_version(page_path),
            "new_items": built.new,
            "groups": [
                (col, index, group.title)
                for col, column in enumerate(built.columns)
                for index, group in enumerate(column)
            ],
        }

    def render_grid(request: Request, editing: bool, extra: list[str] | None = None) -> Response:
        built, notices = catalog()
        context = grid_context(built, (extra or []) + notices, editing)
        response = templates.TemplateResponse(request, "_grid.html", context)
        if extra:
            response.headers["X-Jikido-Refused"] = "1"
        return response

    def side_context(
        built: items.Catalog,
        side: str,
        request: Request,
        refused: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """One side column's widgets. Signed in, the list widgets offer their actions and carry
        the fingerprint of the file as read here; refused names a widget's notice."""
        current, _ = store.load()
        parsed, _, sent = tasks.snapshot()
        found = {task_list.key: task_list for task_list in parsed.lists} if parsed else {}
        saved_panels, _ = panel_store.load()
        sides = current.widgets.sides(list(found), [saved.panel.panel for saved in saved_panels])
        signed_in = session.signed_in(settings, request)
        saved_reports, _ = report_store.load()
        hides, _ = panels.hidden(settings.data_dir)
        shown_panels = {}
        for saved in saved_panels:
            shown, kept = panels.split(saved, hides.get(saved.panel.panel, {}))
            shown_panels[saved.panel.panel] = {
                "title": saved.panel.title,
                "link": saved.panel.link,
                "lines": shown,
                "hidden": kept if signed_in else [],
            }

        def lists_on(where: str) -> list[str]:
            return [w for w in sides[where] if w.startswith("list:") and w[5:] in found]

        # The lists' own icons follow the last list on the right, or on the left when every
        # list is there; with no lists, the foot of the right column.
        tools_side = "left" if lists_on("left") and not lists_on("right") else "right"
        return status(built) | {
            "widgets": sides[side],
            "list_tools": signed_in and side == tools_side,
            "last_list": (lists_on(tools_side) or [""])[-1],
            "lists": found,
            "generated": {
                key: generated(saved_reports, names)
                for key, names in current.lists.reporters.items()
                if key in found
            },
            "panels": shown_panels,
            "fingerprint": sent,
            "can_edit_lists": signed_in,
            "lists_editable": settings.edit_password is not None,
            "refused": refused or {},
        }

    def need_session(request: Request) -> None:
        if not session.signed_in(settings, request):
            raise HTTPException(401, "sign in to edit")

    def write(request: Request, attempt: Callable[[], None]) -> Response:
        """Run one write; a refusal comes back as the grid redrawn with a notice."""
        need_session(request)
        try:
            attempt()
        except pagefile.StaleError:
            return render_grid(request, True, ["the file changed since the page read it; reloaded"])
        except pagefile.EditError as exc:
            return render_grid(request, True, [str(exc)])
        return render_grid(request, True)

    def menu_context() -> dict[str, Any]:
        return {
            "infra_pages": docs.pages(docs_dir),
            "uploaded": docs.uploads(docs_dir),
            "uploads_set": docs.UPLOADS,
            "has_devices": bool(devices()),
            "has_cameras": store.load()[0].cameras is not None,
            "editable": settings.edit_password is not None,
        }

    def render_menu(request: Request, notice: str = "") -> Response:
        """The menu redrawn and left open, after an upload or a removal."""
        context = menu_context() | {"menu_open": True, "menu_notice": notice}
        response = templates.TemplateResponse(request, "_menu.html", context)
        if notice:
            response.headers["X-Jikido-Refused"] = "1"
        return response

    @router.get("/", response_class=HTMLResponse)
    def page(
        request: Request, q: str | None = None, skip: str | None = None, slot: str | None = None
    ) -> Response:
        built, notices = catalog()
        current, _ = store.load()
        if q:
            target = resolve(built.launchable(), q, current.links.search, devices())
            if target is not None:
                return RedirectResponse(target, status_code=302)
        context = header_context(current.header, skip, slot) | grid_context(built, notices)
        context |= {
            "sides": {side: side_context(built, side, request) for side in ("left", "right")},
            "query": q or "",
            "search": current.links.search or "",
            "signed_in": session.signed_in(settings, request),
            "new_count": len(built.new),
        }
        return templates.TemplateResponse(request, "page.html", context | menu_context())

    @router.post("/dismiss", status_code=204)
    def dismiss(subject: str, problem: str) -> Response:
        """Hide a yellow line until midnight; only a warning showing now can be dismissed.
        No session: it hides one line for a day and writes only the dataset."""
        now = clock()
        found = everything(now).worst(subject)
        if found is None or found.state != "warn" or found.problem != problem:
            raise HTTPException(404, "no such warning showing")
        page, _ = store.load()
        snooze.dismiss(settings.data_dir, subject, problem, now, page.header.zone)
        return Response(status_code=204, headers={"HX-Trigger": "jikido-status"})

    def panel_write(request: Request, name: str, write: Callable[[panels.Saved], None]) -> Response:
        """Hide or show one panel line from edit mode; both sides redraw."""
        need_session(request)
        try:
            saved = panel_store.read(name)
        except (OSError, ValueError) as exc:
            raise HTTPException(404, "no such panel") from exc
        redraw = {"HX-Trigger": "jikido-status"}
        try:
            write(saved)
        except panels.StaleLineError as exc:
            return Response(str(exc), status_code=409, headers=redraw)
        return Response(status_code=204, headers=redraw)

    @router.post("/panel/{name}/hide")
    def hide_line(request: Request, name: str, key: str, line: str) -> Response:
        return panel_write(
            request, name, lambda saved: panels.hide(settings.data_dir, saved, key, line)
        )

    @router.post("/panel/{name}/show")
    def show_line(request: Request, name: str, key: str) -> Response:
        return panel_write(request, name, lambda _: panels.show(settings.data_dir, name, key))

    def lists_page(
        request: Request,
        text: str,
        sent: str,
        notices: list[str],
        status_code: int = 200,
        stale: bool = False,
    ) -> Response:
        context = {
            "text": text,
            "fingerprint": sent,
            "notices": notices,
            "stale": stale,
            "editable": settings.edit_password is not None,
            "can_save": session.signed_in(settings, request),
        }
        return templates.TemplateResponse(request, "lists.html", context, status_code=status_code)

    @router.get("/lists", response_class=HTMLResponse)
    def lists_view(request: Request, saved: bool = False) -> Response:
        """The whole of tasks.md in a text box; with no file, a starting list."""
        notices = ["Saved."] if saved else []
        try:
            data = tasks.read()
        except OSError as exc:
            return lists_page(request, "", "", [lists.cannot_read(exc)])
        if data is None:
            return lists_page(request, lists.STARTER, lists.fingerprint(b""), notices)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("utf-8", errors="replace")
            notices.append(lists.REPLACED)
        return lists_page(request, text, lists.fingerprint(data), notices)

    @router.post("/lists", response_class=HTMLResponse)
    async def save_lists(request: Request) -> Response:
        """Save the text box, if tasks.md is still the file the box was filled from."""
        if settings.edit_password is None:
            raise HTTPException(403, "editing is off: JIKIDO_EDIT_PASSWORD is not set")
        need_session(request)
        form = parse_qs((await request.body()).decode("utf-8", errors="replace"))
        sent = form.get("fingerprint", [""])[0]
        text = form.get("text", [""])[0]
        try:
            await asyncio.to_thread(tasks.save, sent, text)
        except pagefile.StaleError:
            return lists_page(request, text, sent, [lists.STALE], 409, stale=True)
        except pagefile.EditError as exc:
            return lists_page(request, text, sent, [str(exc)], 413)
        except OSError as exc:
            return lists_page(request, text, sent, [f"tasks.md: cannot save: {exc.strerror}"], 500)
        return RedirectResponse("/lists?saved=1", status_code=303)

    def list_action(
        request: Request, action: str, change: lists.Change, body: ListAction, moved: list[str]
    ) -> Response:
        """Apply one item action and answer with the widget's side column, read afresh."""
        refused, status_code = "", 200
        try:
            tasks.change(body.fingerprint, change, create=action == "new-list")
        except pagefile.StaleError:
            refused, status_code = lists.STALE_ITEM, 409
        except pagefile.EditError as exc:
            refused, status_code = str(exc), 400
        built, _ = catalog()
        refusals = {body.key: refused} if refused else None
        context = side_context(built, body.side, request, refusals)
        response = templates.TemplateResponse(
            request, "_side.html", context, status_code=status_code
        )
        if refused:
            response.headers["X-Jikido-Refused"] = "1"
        elif moved:
            response.headers["X-Jikido-Item"] = moved[0]
        return response

    @router.post("/lists/item/{action}", response_class=HTMLResponse)
    async def list_item(action: str, request: Request) -> Response:
        """One change to one item from a list widget, behind the session and the fingerprint.
        The session is checked before the body is read, so any request signed out gets 401."""
        if settings.edit_password is None:
            raise HTTPException(403, "editing is off: JIKIDO_EDIT_PASSWORD is not set")
        need_session(request)
        if action not in LIST_ACTIONS:
            raise HTTPException(404)
        try:
            body = ListAction.model_validate_json(await request.body())
        except ValidationError as exc:
            raise HTTPException(422, "not a list action") from exc
        moved: list[str] = []
        change = list_change(action, body, moved)
        return await asyncio.to_thread(list_action, request, action, change, body, moved)

    @router.get("/tasks.md")
    def tasks_md() -> Response:
        """tasks.md as it is, to read or download."""
        try:
            data = tasks.read()
        except OSError as exc:
            raise HTTPException(404) from exc
        if data is None:
            raise HTTPException(404)
        return Response(
            data,
            media_type="text/markdown; charset=utf-8",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @router.get("/cameras", response_class=HTMLResponse)
    def cameras_page(request: Request) -> Response:
        cameras = store.load()[0].cameras
        if cameras is None:
            raise HTTPException(404)
        return templates.TemplateResponse(
            request, "cameras.html", {"cameras": cameras}, headers={"Cache-Control": "no-store"}
        )

    @router.get("/devices", response_class=HTMLResponse)
    def devices_page(request: Request) -> Response:
        """Every device, read-only; absent when none are stored."""
        listed = devices()
        if not listed:
            raise HTTPException(404)
        return templates.TemplateResponse(request, "devices.html", {"devices": listed})

    @router.get("/partials/header", response_class=HTMLResponse)
    def header(request: Request, skip: str | None = None, slot: str | None = None) -> HTMLResponse:
        current, _ = store.load()
        context = header_context(current.header, skip, slot)
        return templates.TemplateResponse(request, "_header.html", context)

    @router.get("/partials/grid", response_class=HTMLResponse)
    def grid(request: Request, edit: bool = False) -> Response:
        return render_grid(request, edit and session.signed_in(settings, request))

    @router.get("/partials/side/{side}", response_class=HTMLResponse)
    def side(request: Request, side: Literal["left", "right"]) -> Response:
        built, _ = catalog()
        return templates.TemplateResponse(request, "_side.html", side_context(built, side, request))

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

    @router.get("/partials/picker", response_class=HTMLResponse)
    def picker(request: Request, col: int, index: int) -> Response:
        need_session(request)
        built, _ = catalog()
        try:
            group = built.columns[col][index]
        except IndexError as exc:
            raise HTTPException(404) from exc
        holders: dict[str, list[str]] = {}
        for column in built.columns:
            for view in column:
                for item in view.items:
                    holders.setdefault(item.key, []).append(view.title)
        here = {item.key for item in group.items}
        entries = [
            (item, holders.get(item.key, []))
            for item in sorted(built.items.values(), key=lambda i: (i.title.lower(), i.key))
            if item.key not in here
        ]
        context = {"group": group, "col": col, "index": index, "entries": entries}
        return templates.TemplateResponse(request, "_picker.html", context)

    @router.get("/partials/item", response_class=HTMLResponse)
    def item(request: Request, key: str) -> Response:
        need_session(request)
        built, _ = catalog()
        current, _ = store.load()
        found = built.items.get(key)
        context = {
            "key": key,
            "item": found,
            "kind": kind(current, key, built.items),
            "override": current.titles.get(key, ""),
            "chosen": current.icons.get(key),
            "note": current.notes.get(key, ""),
        }
        return templates.TemplateResponse(request, "_item.html", context)

    @router.get("/partials/settings", response_class=HTMLResponse)
    def settings_dialog(request: Request) -> Response:
        need_session(request)
        version = pagefile.current_version(page_path)
        current, _ = store.load()
        text = messages.text(settings.data_dir)
        context = {
            "header": current.header,
            "settings_version": version,
            "cameras": current.cameras,
            "logo": current.header.logo,
            "messages_text": text,
            "messages_version": pagefile.version(text),
        }
        return templates.TemplateResponse(request, "_settings.html", context)

    def icon_results(
        request: Request,
        key: str,
        q: str,
        logo: bool,
        error: str = "",
        uploaded: str = "",
    ) -> Response:
        """The picker's results. For the logo they are the dataset's own icons only, and a
        choice sets the logo instead of an item's icon."""
        mdi = frozenset() if logo else icons.mdi_names()
        found = icons.search(q, icons.own(icons_dir), mdi)
        context = {"key": key, "names": found, "error": error, "logo": logo, "query": q}
        response = templates.TemplateResponse(request, "_icons.html", context)
        if error:
            response.headers["X-Jikido-Refused"] = "1"
        if uploaded:
            response.headers["X-Jikido-Icon"] = uploaded
        return response

    @router.get("/partials/icons", response_class=HTMLResponse)
    def icon_search(request: Request, key: str = "", q: str = "", logo: bool = False) -> Response:
        need_session(request)
        return icon_results(request, key, q, logo)

    @router.post("/edit/icon", response_class=HTMLResponse)
    async def upload_icon(
        request: Request, name: str, key: str = "", logo: bool = False
    ) -> Response:
        need_session(request)
        data = await request.body()
        try:
            stored = icons.save_upload(icons_dir, name, data)
        except icons.UploadError as exc:
            return icon_results(request, key, "", logo, error=str(exc))
        return icon_results(request, key, PurePath(stored).stem, logo, uploaded=stored)

    @router.post("/edit/page", response_class=HTMLResponse)
    async def upload_page(request: Request, file: str, name: str) -> Response:
        """One HTML page into the page's own set, under the menu name given."""
        need_session(request)
        data = await request.body()
        try:
            docs.save_upload(docs_dir, file, name, data)
        except docs.UploadError as exc:
            return render_menu(request, str(exc))
        return render_menu(request)

    @router.delete("/edit/page/{file}", response_class=HTMLResponse)
    def remove_page(request: Request, file: str) -> Response:
        need_session(request)
        try:
            docs.remove_upload(docs_dir, file)
        except docs.UploadError as exc:
            return render_menu(request, str(exc))
        return render_menu(request)

    @router.post("/edit/header", response_class=HTMLResponse)
    def edit_header(body: HeaderEdit, request: Request) -> Response:
        exclude = {"version"}
        if "cameras" not in body.model_fields_set:
            exclude.add("cameras")
        fields = body.model_dump(exclude=exclude)
        return write(
            request, lambda: pagefile.apply(page_path, body.version, pagefile.set_header(fields))
        )

    @router.post("/edit/logo", response_class=HTMLResponse)
    def edit_logo(body: LogoEdit, request: Request) -> Response:
        """Set or clear the header's logo; the answer is the settings dialog's logo row, with
        a refusal's notice in it, so the dialog stays open on what was typed elsewhere."""
        need_session(request)
        error = ""
        try:
            operation = pagefile.set_logo(body.logo, icons.own(icons_dir))
            pagefile.apply(page_path, body.version, operation)
        except pagefile.StaleError:
            error = "the file changed since the page read it; reloaded"
        except pagefile.EditError as exc:
            error = str(exc)
        current, _ = store.load()
        context = {"logo": current.header.logo, "error": error}
        response = templates.TemplateResponse(request, "_logo.html", context)
        if error:
            response.headers["X-Jikido-Refused"] = "1"
        return response

    @router.post("/edit/messages", response_class=HTMLResponse)
    def edit_messages(body: MessagesEdit, request: Request) -> Response:
        return write(
            request, lambda: messages.write(settings.data_dir, body.messages_version, body.text)
        )

    @router.post("/edit/{operation}", response_class=HTMLResponse)
    def edit(operation: str, body: Edit, request: Request) -> Response:
        need_session(request)
        make = OPERATIONS.get(operation)
        if make is None:
            raise HTTPException(404)

        def attempt() -> None:
            taken = catalog()[0].items if operation == "add-link" else ()
            pagefile.apply(page_path, body.version, make(body, taken))

        return write(request, attempt)

    @router.get("/icons/{name}")
    def icon(name: str) -> FileResponse:
        target = icons_dir / name
        if "/" in name or name.startswith(".") or target.suffix.lower() not in ICON_SUFFIXES:
            raise HTTPException(404)
        if not target.is_file():
            raise HTTPException(404)
        # An SVG opened directly runs in this origin; it may draw, never script.
        headers = {
            "Content-Security-Policy": "script-src 'none'",
            "X-Content-Type-Options": "nosniff",
        }
        return FileResponse(target, headers=headers)

    return router
