import logging
from typing import Any, Dict

from fastapi import HTTPException

from .codebuddy_token_manager import CodeBuddyTokenManager
from .keyword_replacer import apply_keyword_replacement_to_system_message

logger = logging.getLogger(__name__)


class RequestProcessor:
    @staticmethod
    def prepare_payload(request_body: Dict[str, Any]) -> Dict[str, Any]:
        payload = request_body.copy()
        payload["stream"] = True

        messages = payload.get("messages", [])
        if len(messages) == 1 and messages[0].get("role") == "user":
            system_msg = {"role": "system", "content": "You are a helpful assistant."}
            payload["messages"] = [system_msg] + messages

        for msg in payload.get("messages", []):
            if msg.get("role") == "system":
                msg["content"] = apply_keyword_replacement_to_system_message(msg.get("content"))

        return payload

    @staticmethod
    def validate_request(request_body: Dict[str, Any]) -> None:
        if not isinstance(request_body, dict):
            raise HTTPException(status_code=400, detail="Request body must be a JSON object")

        messages = request_body.get("messages")
        if not messages or not isinstance(messages, list):
            raise HTTPException(status_code=400, detail="Messages field is required and must be an array")

        if not messages:
            raise HTTPException(status_code=400, detail="At least one message is required")

        for i, msg in enumerate(messages):
            if not isinstance(msg, dict):
                raise HTTPException(status_code=400, detail=f"Message {i} must be an object")
            if "role" not in msg or "content" not in msg:
                raise HTTPException(status_code=400, detail=f"Message {i} must have 'role' and 'content' fields")


class CredentialManager:
    @staticmethod
    async def get_valid_credential(token_manager: CodeBuddyTokenManager) -> Dict[str, Any]:
        try:
            credential = await token_manager.get_next_credential()
            if not credential:
                raise HTTPException(status_code=401, detail="No available CodeBuddy credentials")

            bearer_token = credential.get("bearer_token")
            if not bearer_token:
                raise HTTPException(status_code=401, detail="Invalid CodeBuddy credential")

            return credential
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Credential retrieval failed: {e}")
            raise HTTPException(status_code=401, detail="Credential retrieval failed")
