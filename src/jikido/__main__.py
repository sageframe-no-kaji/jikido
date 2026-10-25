"""Entry point: `python -m jikido` or `jikido` serves the app with uvicorn."""

import os

import uvicorn


def main() -> None:
    """Serve the app on JIKIDO_HOST:JIKIDO_PORT."""
    uvicorn.run(
        "jikido.app:create_app",
        factory=True,
        host=os.environ.get("JIKIDO_HOST", "0.0.0.0"),  # all interfaces: runs inside a container
        port=int(os.environ.get("JIKIDO_PORT", "8000")),
    )


if __name__ == "__main__":
    main()
