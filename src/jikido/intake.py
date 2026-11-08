"""The intake: `POST /push/<kind>/<name>` behind the push token.

Every push is validated before anything is written. A refused push leaves the last good copy
in place and says why.
"""

import re
import secrets
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import ValidationError

from jikido.config import Settings
from jikido.docs import UPLOADS
from jikido.inventory import InventoryError, entry_count, validate
from jikido.panels import MAX_PANEL_BYTES, Panel, PanelStore
from jikido.reports import MAX_REPORT_BYTES, Report, ReportStore
from jikido.storage import PagesError, store_pages, write_atomic

MAX_INVENTORY_BYTES = 5 * 1024 * 1024
SET_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def make_router(settings: Settings) -> APIRouter:
    """The push routes, bound to one dataset and one token."""

    def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
        if settings.push_token is None:
            raise HTTPException(503, "pushes are off: JIKIDO_PUSH_TOKEN is not set")
        sent = (authorization or "").removeprefix("Bearer ").strip()
        if not secrets.compare_digest(sent.encode(), settings.push_token.encode()):
            raise HTTPException(401, "wrong or missing push token")

    router = APIRouter(prefix="/push", dependencies=[Depends(require_token)])

    async def read_body(request: Request, limit: int) -> bytes:
        body = b""
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise HTTPException(413, f"larger than {limit} bytes")
            body += chunk
        if not body:
            raise HTTPException(400, "empty body")
        return body

    @router.post("/inventory/{name}")
    async def push_inventory(name: str, request: Request) -> dict[str, object]:
        body = await read_body(request, MAX_INVENTORY_BYTES)
        try:
            model = validate(name, body.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise HTTPException(422, f"{name}.yaml is not UTF-8") from exc
        except InventoryError as exc:
            raise HTTPException(422, str(exc)) from exc
        write_atomic(settings.data_dir / "inventory" / f"{name}.yaml", body)
        return {"stored": f"{name}.yaml", "entries": entry_count(model)}

    def refused(exc: ValidationError) -> HTTPException:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        return HTTPException(422, problems)

    @router.post("/report/{name}")
    async def push_report(name: str, request: Request) -> dict[str, object]:
        body = await read_body(request, MAX_REPORT_BYTES)
        try:
            report = Report.model_validate_json(body)
        except ValidationError as exc:
            raise refused(exc) from exc
        if name != report.reporter:
            raise HTTPException(422, "reporter must match the name in the push URL")
        saved = ReportStore(settings.data_dir).save(report, datetime.now(UTC))
        return {
            "stored": f"{name}.json",
            "entries": len(report.entries),
            "received": saved.received.isoformat(),
        }

    @router.post("/panel/{name}")
    async def push_panel(name: str, request: Request) -> dict[str, object]:
        body = await read_body(request, MAX_PANEL_BYTES)
        try:
            panel = Panel.model_validate_json(body)
        except ValidationError as exc:
            raise refused(exc) from exc
        if name != panel.panel:
            raise HTTPException(422, "panel must match the name in the push URL")
        saved = PanelStore(settings.data_dir).save(panel, datetime.now(UTC))
        return {
            "stored": f"{name}.json",
            "lines": len(panel.lines),
            "received": saved.received.isoformat(),
        }

    @router.post("/pages/{name}")
    async def push_pages(name: str, request: Request) -> dict[str, object]:
        if not SET_NAME.match(name):
            raise HTTPException(422, "a page set name is lowercase letters, digits, - and _")
        if name == UPLOADS:
            raise HTTPException(422, f"{UPLOADS} is the page's own set; push under another name")
        body = await read_body(request, MAX_INVENTORY_BYTES * 4)
        try:
            count = store_pages(settings.data_dir / "docs", name, body)
        except PagesError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"stored": name, "files": count}

    return router
