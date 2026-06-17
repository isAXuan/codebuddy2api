"""Logging setup for CodeBuddy2API.

All log parameters (level, rotation, retention, compression) are read from
the config module so they can be changed at runtime via the Settings UI.

Import-order contract: this module does NOT import config at module top
level. config imports nothing from logging at module level either. The
handlers self-initialize at the bottom of this module via a lazy config
import, which triggers config's full load (if not already loaded) without
any cycle. Both ``import src.core.config`` first and ``import
src.core.logging`` first are safe.
"""
import sys
from pathlib import Path
from typing import Any, Dict

from loguru import logger

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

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
_default_handler_removed = False


def _build_handlers(level: str) -> None:
    """(Re)create stderr + both file handlers at the given level."""
    # Lazy import avoids any module-level config dependency (see module docstring).
    from src.core.config import (
        get_log_compression,
        get_log_retention,
        get_log_rotation,
    )

    # Remove loguru's default handler (id=0) exactly once, so stderr isn't
    # duplicated by the default-format handler alongside our own.
    global _default_handler_removed
    if not _default_handler_removed:
        try:
            logger.remove(0)
        except ValueError:
            # Already gone (e.g. module reloaded).
            pass
        _default_handler_removed = True

    # Remove existing handlers tracked by us.
    for name in list(_handler_ids.keys()):
        hid = _handler_ids.pop(name, None)
        if hid is None:
            continue
        try:
            logger.remove(hid)
        except ValueError:
            # Handler already gone from loguru (e.g. externally cleared).
            pass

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
        filter=lambda record: record["extra"].get("log_type") == "REQUEST_RESPONSE",
    )


def apply_log_level(level: str) -> None:
    """Rebuild every handler at the given level.

    This is also what makes log-level / rotation / compression changes take
    effect at runtime — all three handlers are recreated from the current
    config values, so they are no longer pinned to DEBUG.
    """
    _build_handlers(level.upper())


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


# Self-initialize handlers on first import. The lazy config import triggers
# config's full load (load_config) if it hasn't run yet; config never imports
# logging at module level, so there is no cycle.
if not _handler_ids:
    from src.core.config import get_log_level

    _build_handlers(get_log_level())
