"""The FastAPI application: one process serves the page, the push API and pushed pages."""

import asyncio
import contextlib
import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from jikido import docs, intake, views
from jikido.config import Settings
from jikido.page import PageStore
from jikido.weather import Weather

PACKAGE_DIR = Path(__file__).parent


@cache
def asset(path: str) -> str:
    """A static file's URL with its content hash, so a changed file gets a new address."""
    digest = hashlib.sha256((PACKAGE_DIR / "static" / path).read_bytes()).hexdigest()[:12]
    return f"/static/{path}?v={digest}"


def create_app(
    settings: Settings | None = None, client: httpx.AsyncClient | None = None
) -> FastAPI:
    """Build the application against one dataset; client is the outbound HTTP client."""
    settings = settings or Settings.from_env()
    store = PageStore(settings.data_dir / "page.yaml")
    weather = Weather(lambda: store.load()[0].header, client or httpx.AsyncClient())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(weather.run())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await weather.client.aclose()

    app = FastAPI(
        title="Jikidō", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.weather = weather
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")
    templates.env.globals["asset"] = asset

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
    app.include_router(views.make_router(settings, store, weather, templates))
    app.include_router(intake.make_router(settings))
    app.include_router(docs.make_router(settings))
    return app
