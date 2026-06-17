"""Backward-compatible shim. The canonical home for request prep and
credential selection is now ``src.services.chat_service``.

These re-exports keep the names that ``anthropic_router`` and tests still
import; they will be removed in step 7 / once all callers migrate.
"""
from typing import Any, Dict

from fastapi import HTTPException

from src.providers.codebuddy.token_manager import CodeBuddyTokenManager
from src.services.chat_service import (  # noqa: F401
    ChatService,
    _load_simplified_claude_system_prompt,
    _replace_billing_header_system_prompt,
)


class RequestProcessor:
    """Static facade preserved for legacy callers."""

    @staticmethod
    def parse_and_validate_request(request_body: Dict[str, Any]):
        return ChatService.parse_request(request_body)

    @staticmethod
    def prepare_payload(request) -> Dict[str, Any]:
        return ChatService.prepare_payload(request)


class CredentialManager:
    """Static facade preserved for legacy callers; new code should call
    ``ChatService.select_credential`` on the per-request instance.
    """

    @staticmethod
    async def get_valid_credential(token_manager: CodeBuddyTokenManager) -> Dict[str, Any]:
        try:
            credential = await token_manager.get_next_credential()
            if not credential:
                raise HTTPException(
                    status_code=401, detail="No available CodeBuddy credentials"
                )
            bearer_token = credential.get("bearer_token")
            if not bearer_token:
                raise HTTPException(
                    status_code=401, detail="Invalid CodeBuddy credential"
                )
            return credential
        except HTTPException:
            raise
        except Exception as e:
            from src.core.logging import logger
            logger.error(f"Credential retrieval failed: {e}")
            raise HTTPException(status_code=401, detail="Credential retrieval failed")
