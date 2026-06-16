from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel


class CredentialData(BaseModel):
    bearer_token: str
    user_id: Optional[str] = None
    created_at: Optional[int] = None
    expires_in: Optional[int] = None
    refresh_token: Optional[str] = None
    token_type: str = "Bearer"
    scope: Optional[str] = None
    domain: Optional[str] = None
    session_state: Optional[str] = None
    user_info: Optional[Dict[str, Any]] = None
    full_response: Optional[Dict[str, Any]] = None


class CredentialListItem(BaseModel):
    index: int
    filename: str
    user_id: str
    email: Optional[str] = None
    name: Optional[str] = None
    created_at: Optional[int] = None
    expires_in: Optional[int] = None
    expires_at: Optional[int] = None
    time_remaining: Optional[int] = None
    is_expired: bool = False
    token_type: str = "Bearer"
    scope: Optional[str] = None
    domain: Optional[str] = None
    has_refresh_token: bool = False
    session_state: Optional[str] = None
    has_token: bool = False
    time_remaining_str: str = "Unknown"


class AuthStartResult(BaseModel):
    success: bool
    method: Optional[str] = None
    auth_state: Optional[str] = None
    verification_uri_complete: Optional[str] = None
    verification_uri: Optional[str] = None
    token_endpoint: Optional[str] = None
    expires_in: Optional[int] = None
    interval: Optional[int] = None
    status: Optional[str] = None
    instructions: Optional[str] = None
    message: Optional[str] = None
    platform: Optional[str] = None
    error: Optional[str] = None


class AuthPollResult(BaseModel):
    status: Literal["pending", "success", "error", "unknown"]
    message: Optional[str] = None
    code: Optional[int] = None
    token_data: Optional[Dict[str, Any]] = None
    response_text: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
