import json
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

logger.remove()

# Rotation: roll the file when it reaches 10 MB. The {time:YYYY-MM-DD}
# template in the filename gives one file per calendar day, so the
# result is "at most 10 MB per file, one file per day, max 3 days kept".
LOG_ROTATION = "10 MB"
LOG_RETENTION = "3 days"

_handler_ids = {
    "stderr": logger.add(
        sys.stderr,
        level="DEBUG",
        format=_stderr_format,
    ),
    "file": logger.add(
        LOG_DIR / "codebuddy2api_{time:YYYY-MM-DD}.log",
        rotation=LOG_ROTATION,
        retention=LOG_RETENTION,
        compression="gz",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        encoding="utf-8",
    ),
    "request_response": logger.add(
        LOG_DIR / "request_response_{time:YYYY-MM-DD}.log",
        rotation=LOG_ROTATION,
        retention=LOG_RETENTION,
        compression="gz",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {message}",
        encoding="utf-8",
        filter=lambda record: "REQUEST_RESPONSE" in record["extra"].get("log_type", ""),
    ),
}


def apply_log_level(level: str) -> None:
    logger.remove(_handler_ids["stderr"])
    _handler_ids["stderr"] = logger.add(
        sys.stderr,
        level=level.upper(),
        format=_stderr_format,
    )


def log_request(api_type: str, payload: Dict[str, Any], model: str, stream: bool) -> None:
    log_data = {
        "type": "REQUEST",
        "api": api_type,
        "model": model,
        "stream": stream,
        "payload": payload,
    }
    logger.bind(log_type="REQUEST_RESPONSE").debug(json.dumps(log_data, ensure_ascii=False))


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
    logger.bind(log_type="REQUEST_RESPONSE").debug(json.dumps(log_data, ensure_ascii=False, default=str))


def log_stream_chunk(api_type: str, chunk: str) -> None:
    logger.bind(log_type="REQUEST_RESPONSE").debug(chunk)
