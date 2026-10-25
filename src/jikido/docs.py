"""Pushed page sets, served read-only under /docs/ at the paths they were sent with."""

import html
import mimetypes

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from jikido.config import Settings


def make_router(settings: Settings) -> APIRouter:
    """Routes that read docs/ in the dataset and nothing else."""
    docs_dir = settings.data_dir / "docs"
    router = APIRouter(prefix="/docs")

    def page_sets() -> list[str]:
        if not docs_dir.is_dir():
            return []
        return sorted(p.name for p in docs_dir.iterdir() if p.is_dir() and p.name[0] != ".")

    @router.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        items = "".join(
            f'<li><a href="{html.escape(s)}/">{html.escape(s)}</a></li>' for s in page_sets()
        )
        return HTMLResponse(f"<!doctype html><title>Pages</title><ul>{items}</ul>")

    @router.get("/{set_name}/{path:path}")
    def page(set_name: str, path: str) -> FileResponse:
        if set_name not in page_sets():
            raise HTTPException(404)
        root = (docs_dir / set_name).resolve()
        target = (root / path).resolve()
        if not target.is_relative_to(root):
            raise HTTPException(404)
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            raise HTTPException(404)
        media_type, _ = mimetypes.guess_type(target.name)
        return FileResponse(target, media_type=media_type or "application/octet-stream")

    return router
