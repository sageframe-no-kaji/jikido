"""The FastAPI application: one process serves the page, the push API and pushed pages."""

import asyncio
import contextlib
import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import time
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from jikido import checker, docs, intake, items, lists, views
from jikido.config import Settings
from jikido.page import PageStore
from jikido.watch import Watch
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
    watch = Watch()

    def targets() -> list[checker.Target]:
        page = store.load()[0]
        services, _ = items.load_services(settings.data_dir)
        hosts, _ = items.load_all_hosts(settings.data_dir, page)
        return checker.targets(page, services, hosts)

    watcher = checker.Checker(watch, targets, checker.prober(weather.client))
    tasks = lists.ListsFile(settings.data_dir)

    def reset_when() -> tuple[ZoneInfo, time]:
        page = store.load()[0]
        return page.header.zone, page.lists.at

    resetter = lists.Resetter(tasks, reset_when)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        with contextlib.suppress(Exception):  # a reset missed while the service was down
            await asyncio.to_thread(resetter.tick)
        loops = [
            asyncio.create_task(weather.run()),
            asyncio.create_task(watcher.run()),
            asyncio.create_task(resetter.run()),
        ]
        yield
        for task in loops:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await weather.client.aclose()

    app = FastAPI(
        title="Jikidō", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.weather = weather
    app.state.watch = watch
    templates = Jinja2Templates(directory=PACKAGE_DIR / "templates")
    templates.env.globals["asset"] = asset

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
    app.include_router(
        views.make_router(settings, store, weather, templates, watch=watch, tasks=tasks)
    )
    app.include_router(intake.make_router(settings))
    app.include_router(docs.make_router(settings))
    return app
