import asyncio
import logging
from typing import Optional

import httpx

from config import get_ssl_verify

logger = logging.getLogger(__name__)

_client_lock = asyncio.Lock()
_http_client_pool: Optional[httpx.AsyncClient] = None


def _build_client_config() -> dict:
    return {
        "verify": get_ssl_verify(),
        "timeout": httpx.Timeout(300.0, connect=30.0, read=300.0),
        "limits": httpx.Limits(max_keepalive_connections=20, max_connections=100),
    }


async def get_http_client() -> httpx.AsyncClient:
    global _http_client_pool
    if _http_client_pool is None:
        async with _client_lock:
            if _http_client_pool is None:
                _http_client_pool = httpx.AsyncClient(**_build_client_config())
    return _http_client_pool


async def close_http_client():
    global _http_client_pool
    async with _client_lock:
        if _http_client_pool is not None:
            await _http_client_pool.aclose()
            _http_client_pool = None


class AppLifecycleManager:
    @staticmethod
    async def startup():
        logger.info("Initializing HTTP connection pool...")
        await get_http_client()
        logger.info("HTTP connection pool initialized")

    @staticmethod
    async def shutdown():
        logger.info("Shutting down HTTP connection pool...")
        await close_http_client()
        logger.info("HTTP connection pool closed")


lifecycle_manager = AppLifecycleManager()
