"""FastAPI application factory.

Extracted from web.py per docs/structure-refactor/04-migration-plan.md
step 8. Exporting ``create_app()`` lets tests (or future deployment
targets) instantiate a fresh, isolated app without re-running the
launcher in web.py.

The module also exposes a module-level ``app`` instance so existing
deploy commands like ``hypercorn src.main:app`` keep working. The
original ``hypercorn web:app`` entry point continues to work too,
because web.py imports and re-exports the same ``app``.
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.api.routers.anthropic import router as anthropic_router
from src.api.routers.codebuddy_openai import router as codebuddy_router
from src.api.routers.frontend import ASSETS_DIR
from src.api.routers.frontend import router as frontend_router
from src.api.routers.oauth import router as codebuddy_auth_router
from src.api.routers.settings import router as settings_router
from src.core.http_client import lifecycle_manager
from src.core.logging import logger
from src.providers.codebuddy.api_client import CodeBuddyAPIClient
from src.providers.codebuddy.token_manager import CodeBuddyTokenManager
from src.services.auth_flow import AuthFlowService
from src.services.stats import UsageStatsManager


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting CodeBuddy2API Service")
    try:
        app.state.usage_stats = UsageStatsManager()
        app.state.token_manager = CodeBuddyTokenManager(usage_stats=app.state.usage_stats)
        app.state.api_client = CodeBuddyAPIClient()
        app.state.auth_flow = AuthFlowService()
        await lifecycle_manager.startup()
        yield
    finally:
        await lifecycle_manager.shutdown()
        logger.info("CodeBuddy2API Service stopped")


def create_app() -> FastAPI:
    """Build a fully-wired FastAPI app. Safe to call multiple times in tests."""
    app = FastAPI(
        title="CodeBuddy2API",
        description="CodeBuddy API proxy with OpenAI and Anthropic compatible interfaces",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(frontend_router, tags=["Frontend"])

    # Serve local frontend assets (Tailwind CSS + Font Awesome) under /assets.
    # Mounted on the app directly (not the sub-router) so StaticFiles path
    # matching works reliably.
    if os.path.isdir(ASSETS_DIR):
        app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")
    app.include_router(
        codebuddy_auth_router,
        prefix="/codebuddy",
        tags=["CodeBuddy OAuth2 Authentication"],
    )
    app.include_router(codebuddy_router, prefix="/codebuddy", tags=["OpenAI Compatible API"])
    app.include_router(anthropic_router, prefix="/codebuddy", tags=["Anthropic Compatible API"])
    app.include_router(settings_router, prefix="/api", tags=["Settings Management"])

    @app.get("/health")
    async def health_check():
        return {"status": "healthy", "service": "codebuddy2api"}

    @app.get("/")
    async def root():
        return {
            "service": "CodeBuddy2API",
            "version": "1.0.0",
            "description": "CodeBuddy API proxy with OpenAI and Anthropic compatible interfaces",
            "endpoints": {
                "openai_chat": "/codebuddy/v1/chat/completions",
                "openai_models": "/codebuddy/v1/models",
                "anthropic_messages": "/codebuddy/v1/messages",
                "credentials": "/codebuddy/v1/credentials",
                "auth_start": "/codebuddy/auth/start",
                "auth_poll": "/codebuddy/auth/poll",
                "settings": "/api/settings",
            },
        }

    return app


# Module-level app for ``hypercorn src.main:app`` and equivalent direct
# imports. Tests should call ``create_app()`` to get an isolated instance.
app = create_app()
