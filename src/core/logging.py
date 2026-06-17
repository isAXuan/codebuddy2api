"""Logging setup for CodeBuddy2API.

All log parameters (level, rotation, retention, compression) are read from
the config module so they can be changed at runtime via the Settings UI.

Circular-import note: ``config`` imports ``apply_log_level`` from this module
at the end of its own import. To avoid an import cycle, this module does NOT
import config at module top-level; it reads config lazily inside functions.
"""
import sys
from typing import Any, Dict

from loguru import logger

from src.core.config import LOG_DIR

_stderr_format = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
    "<level>{message}</level>"
)

_file_format = "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}"
_request_format = "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {message}"

# Handler id tracking so apply_log_level can rebuild all handlers.
_handler_ids: Dict[str, int] = {}


def _build_handlers(level: str) -> None:
    """(Re)create stderr + both file handlers at the given level."""
    from src.core.config import (
        get_log_compression,
        get_log_retention,
        get_log_rotation,
    )

    # Remove existing handlers tracked by us.
    for name, hid in list(_handler_ids.items()):
        try:
            logger.remove(hid)
        except ValueError:
            pass
        _handler_ids.pop(name, None)

    _handler_ids["stderr"] = logger.add(
        sys.stderr,
        level=level,
        format=_stderr_format,
    )
    _handler_ids["file"] = logger.add(
        LOG_DIR / "codebuddy2api_{time:YYYY-MM-DD}.log",
        level=level,
        rotation=get_log_rotation(),
        retention=get_log_retention(),
        compression=get_log_compression(),
        format=_file_format,
        encoding="utf-8",
    )
    _handler_ids["request_response"] = logger.add(
        LOG_DIR / "request_response_{time:YYYY-MM-DD}.log",
        level=level,
        rotation=get_log_rotation(),
        retention=get_log_retention(),
        compression=get_log_compression(),
        format=_request_format,
        encoding="utf-8",
        filter=lambda record: "REQUEST_RESPONSE" in record["extra"].get("log_type", ""),
    )


def apply_log_level(level: str) -> None:
    """Rebuild every handler at the given level.

    This is also what makes log-level / rotation / compression changes take
    effect at runtime — all three file handlers are recreated from the current
    config values, so they are no longer pinned to DEBUG.
    """
    _build_handlers(level.upper())


# Initialize handlers on first import. Config is guaranteed to be loaded
# already because config.py calls apply_log_level() at the end of its import,
# which triggers _build_handlers. Guard against double-init just in case.
if not _handler_ids:
    from src.core.config import get_log_level

    _build_handlers(get_log_level())


def log_request(api_type: str, payload: Dict[str, Any], model: str, stream: bool) -> None:
    log_data = {
        "type": "REQUEST",
        "api": api_type,
        "model": model,
        "stream": stream,
        "payload": payload,
    }
    logger.bind(log_type="REQUEST_RESPONSE").debug(log_data)


def log_response(api_type: str, model: str, stream: bool, status: str, body: Any = None, **extra: Any) -> None:
    log_data: Dict[str, Any] = {
        "type": "RESPONSE",
        "api": api_type,
        "model": model,
        "stream": stream,
        "status": status,
    }
    if body is not None:
        log_data["body"] = body
    log_data.update(extra)
    logger.bind(log_type="REQUEST_RESPONSE").debug(log_data)


def log_stream_chunk(api_type: str, chunk: str) -> None:
    logger.bind(log_type="REQUEST_RESPONSE").debug(chunk)
