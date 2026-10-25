"""The intake: `POST /push/<kind>/<name>` behind the push token.

Every push is validated before anything is written. A refused push leaves the last good copy
in place and says why.
"""

import re
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from jikido.config import Settings
from jikido.inventory import InventoryError, entry_count, validate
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
        body = await request.body()
        if len(body) > limit:
            raise HTTPException(413, f"larger than {limit} bytes")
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

    @router.post("/pages/{name}")
    async def push_pages(name: str, request: Request) -> dict[str, object]:
        if not SET_NAME.match(name):
            raise HTTPException(422, "a page set name is lowercase letters, digits, - and _")
        body = await read_body(request, MAX_INVENTORY_BYTES * 4)
        try:
            count = store_pages(settings.data_dir / "docs", name, body)
        except PagesError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"stored": name, "files": count}

    return router
