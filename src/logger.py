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

_handler_ids = {
    "stderr": logger.add(
        sys.stderr,
        level="INFO",
        format=_stderr_format,
    ),
    "file": logger.add(
        LOG_DIR / "codebuddy2api_{time:YYYY-MM-DD}.log",
        rotation="00:00",
        retention="30 days",
        compression="gz",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        encoding="utf-8",
    ),
    "request_response": logger.add(
        LOG_DIR / "request_response_{time:YYYY-MM-DD}.log",
        rotation="00:00",
        retention="30 days",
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
    import json

    messages = payload.get("messages", [])
    msg_summary = []
    for m in messages:
        role = m.get("role", "unknown")
        content = m.get("content", "")
        if isinstance(content, str):
            preview = content[:200] + "..." if len(content) > 200 else content
        elif isinstance(content, list):
            preview = f"[{len(content)} blocks]"
        else:
            preview = str(content)[:200]
        msg_summary.append({"role": role, "content_preview": preview})

    log_data = {
        "type": "REQUEST",
        "api": api_type,
        "model": model,
        "stream": stream,
        "message_count": len(messages),
        "messages_preview": msg_summary,
    }
    logger.bind(log_type="REQUEST_RESPONSE").info(json.dumps(log_data, ensure_ascii=False))


def log_response(api_type: str, model: str, stream: bool, status: str, content_preview: str = "", **extra: Any) -> None:
    import json

    log_data: Dict[str, Any] = {
        "type": "RESPONSE",
        "api": api_type,
        "model": model,
        "stream": stream,
        "status": status,
    }
    if content_preview:
        log_data["content_preview"] = content_preview[:500]
    log_data.update(extra)
    logger.bind(log_type="REQUEST_RESPONSE").info(json.dumps(log_data, ensure_ascii=False))
