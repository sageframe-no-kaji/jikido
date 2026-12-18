FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.24 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv

COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src/ src/
COPY defaults/ defaults/
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" JIKIDO_DATA_DIR=/data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["jikido"]
