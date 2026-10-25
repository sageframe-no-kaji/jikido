"""The FastAPI application: one process serves the page, the push API and pushed pages."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from jikido import docs, intake
from jikido.config import Settings

TEMPLATES_DIR = Path(__file__).parent / "templates"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application against one dataset."""
    settings = settings or Settings.from_env()
    app = FastAPI(title="Jikidō", docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=TEMPLATES_DIR)

    @app.get("/", response_class=HTMLResponse)
    def page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "page.html")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(intake.make_router(settings))
    app.include_router(docs.make_router(settings))
    return app
