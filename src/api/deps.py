"""FastAPI dependency injection factories.

Consolidated from the previous src/auth.py and src/dependencies.py
(see docs/structure-refactor/03-key-splits.md §4).
"""
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer

from src.core.config import get_server_password
from src.providers.codebuddy.api_client import CodeBuddyAPIClient
from src.providers.codebuddy.token_manager import CodeBuddyTokenManager
from src.services.auth_flow import AuthFlowService
from src.services.chat_service import ChatService
from src.usage_stats_manager import UsageStatsManager

security = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Authentication (formerly src/auth.py)
# ---------------------------------------------------------------------------

def authenticate(credentials=Depends(security)) -> str:
    """Authenticate via Authorization: Bearer header (OpenAI style)."""
    password = get_server_password()
    if not password:
        raise HTTPException(
            status_code=500,
            detail="CODEBUDDY_PASSWORD is not configured on the server."
        )

    if credentials is None or credentials.credentials != password:
        raise HTTPException(status_code=403, detail="Invalid password")

    return credentials.credentials


def authenticate_anthropic(request: Request) -> str:
    """Authenticate via x-api-key header (Anthropic style) or Authorization: Bearer."""
    password = get_server_password()
    if not password:
        raise HTTPException(
            status_code=500,
            detail="CODEBUDDY_PASSWORD is not configured on the server."
        )

    api_key = request.headers.get("x-api-key")
    if api_key and api_key == password:
        return api_key

    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        if token == password:
            return token

    raise HTTPException(status_code=403, detail="Invalid password")


# ---------------------------------------------------------------------------
# app.state singletons (formerly src/dependencies.py)
# ---------------------------------------------------------------------------

def get_token_manager(request: Request) -> CodeBuddyTokenManager:
    return request.app.state.token_manager


def get_api_client(request: Request) -> CodeBuddyAPIClient:
    return request.app.state.api_client


def get_usage_stats(request: Request) -> UsageStatsManager:
    return request.app.state.usage_stats


def get_auth_flow(request: Request) -> AuthFlowService:
    """Return the AuthFlowService singleton stored on app.state.

    The service is **stateful** (holds ``_last_auth_state``) and must be
    shared across requests — see docs/structure-refactor/03-key-splits.md §2.2.
    """
    return request.app.state.auth_flow


def get_chat_service(
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
    api_client: CodeBuddyAPIClient = Depends(get_api_client),
    stats: UsageStatsManager = Depends(get_usage_stats),
) -> ChatService:
    """Build a fresh per-request ChatService.

    ChatService is stateless (no per-request mutable fields). The aggregator
    that does hold per-request state is created inside the streaming /
    blocking methods, never stored on the service. See
    docs/structure-refactor/03-key-splits.md §3.0.
    """
    return ChatService(token_manager, api_client, stats)
