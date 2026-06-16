"""
Authentication module for CodeBuddy2API
"""
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer

from src.core.config import get_server_password

security = HTTPBearer(auto_error=False)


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
