"""Entry point for running the Wireless LAN Controller backend."""

import logging

import uvicorn

from controller.api import create_app
from controller.config import ControllerSettings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

settings = ControllerSettings.from_env()
app = create_app(settings=settings)


def main() -> None:
    """Run the FastAPI controller server via Uvicorn."""
    uvicorn.run(
        app,
        host=settings.rest_host,
        port=settings.rest_port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
