"""
Main Web Service for CodeBuddy2API
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import get_log_level, get_server_host, get_server_port
from src.anthropic_router import router as anthropic_router
from src.codebuddy_api_client import CodeBuddyAPIClient
from src.codebuddy_auth_router import router as codebuddy_auth_router
from src.codebuddy_router import router as codebuddy_router
from src.codebuddy_token_manager import CodeBuddyTokenManager
from src.frontend_router import router as frontend_router
from src.http_client import lifecycle_manager
from src.settings_router import router as settings_router
from src.usage_stats_manager import UsageStatsManager

logging.basicConfig(
    level=getattr(logging, get_log_level().upper()),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting CodeBuddy2API Service")
    try:
        app.state.usage_stats = UsageStatsManager()
        app.state.token_manager = CodeBuddyTokenManager(usage_stats=app.state.usage_stats)
        app.state.api_client = CodeBuddyAPIClient()
        await lifecycle_manager.startup()
        yield
    finally:
        await lifecycle_manager.shutdown()
        logger.info("CodeBuddy2API Service stopped")


app = FastAPI(
    title="CodeBuddy2API",
    description="CodeBuddy API proxy with OpenAI and Anthropic compatible interfaces",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(frontend_router, tags=["Frontend"])

app.include_router(codebuddy_auth_router, prefix="/codebuddy", tags=["CodeBuddy OAuth2 Authentication"])

app.include_router(codebuddy_router, prefix="/codebuddy", tags=["CodeBuddy Legacy API"])

app.include_router(codebuddy_router, prefix="/v1", tags=["OpenAI Compatible API"])

app.include_router(anthropic_router, prefix="/anthropic", tags=["Anthropic Compatible API"])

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
            "openai_base": "/v1",
            "openai_chat": "/v1/chat/completions",
            "openai_models": "/v1/models",
            "anthropic_base": "/anthropic",
            "anthropic_messages": "/anthropic/v1/messages",
            "legacy_chat": "/codebuddy/v1/chat/completions",
            "credentials": "/codebuddy/v1/credentials",
            "auth_start": "/codebuddy/auth/start",
            "auth_poll": "/codebuddy/auth/poll",
            "settings": "/api/settings",
        }
    }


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
    logger.info(f"   Base URL: http://{host}:{port}/v1")
    logger.info(f"   Chat: POST http://{host}:{port}/v1/chat/completions")
    logger.info(f"   Models: GET http://{host}:{port}/v1/models")
    logger.info("=" * 60)
    logger.info("API Endpoints (Anthropic):")
    logger.info(f"   Base URL: http://{host}:{port}/anthropic")
    logger.info(f"   Messages: POST http://{host}:{port}/anthropic/v1/messages")
    logger.info("=" * 60)
    logger.info("Legacy Endpoints:")
    logger.info(f"   Chat: POST http://{host}:{port}/codebuddy/v1/chat/completions")
    logger.info(f"   Credentials: GET http://{host}:{port}/codebuddy/v1/credentials")
    logger.info("=" * 60)

    config = Config()
    config.bind = [f"{host}:{port}"]
    config.accesslog = None
    config.errorlog = "-"
    config.loglevel = "INFO"
    config.use_colors = True

    asyncio.run(serve(app, config))
