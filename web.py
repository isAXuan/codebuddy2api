"""Hypercorn launch script for CodeBuddy2API.

The application object lives in src/main.py — this file just imports it,
prints a startup banner, and runs the server. Existing deploy commands
(``python web.py``, ``hypercorn web:app``, ``uv run hypercorn web:app``)
continue to work unchanged.
"""
import asyncio

from src.core.config import get_server_host, get_server_port
from src.core.logging import logger
from src.main import app

__all__ = ["app"]


if __name__ == "__main__":
    from hypercorn.asyncio import serve
    from hypercorn.config import Config

    port = get_server_port()
    host = get_server_host()

    logger.info("=" * 60)
    logger.info("Starting CodeBuddy2API")
    logger.info("=" * 60)
    logger.info(f"Main Service: http://{host}:{port}")
    logger.info("=" * 60)
    logger.info("API Endpoints (OpenAI):")
    logger.info(f"   Base URL: http://{host}:{port}/codebuddy/v1")
    logger.info(f"   Chat: POST http://{host}:{port}/codebuddy/v1/chat/completions")
    logger.info(f"   Models: GET http://{host}:{port}/codebuddy/v1/models")
    logger.info("=" * 60)
    logger.info("API Endpoints (Anthropic):")
    logger.info(f"   Base URL: http://{host}:{port}/codebuddy")
    logger.info(f"   Messages: POST http://{host}:{port}/codebuddy/v1/messages")
    logger.info("=" * 60)
    logger.info("Credentials & Auth:")
    logger.info(f"   Credentials: GET http://{host}:{port}/codebuddy/v1/credentials")
    logger.info(f"   Auth Start: GET http://{host}:{port}/codebuddy/auth/start")
    logger.info("=" * 60)

    config = Config()
    config.bind = [f"{host}:{port}"]
    config.accesslog = None
    config.errorlog = "-"
    config.loglevel = "INFO"

    asyncio.run(serve(app, config))  # type: ignore[arg-type]
