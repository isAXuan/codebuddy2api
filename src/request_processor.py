import logging
from typing import Any, Dict

from fastapi import HTTPException

from .codebuddy_token_manager import CodeBuddyTokenManager
from .keyword_replacer import apply_keyword_replacement_to_system_message
from .models import ChatCompletionRequest

logger = logging.getLogger(__name__)


class RequestProcessor:
    @staticmethod
    def parse_and_validate_request(request_body: Dict[str, Any]) -> ChatCompletionRequest:
        try:
            return ChatCompletionRequest(**request_body)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid request: {str(e)}")

    @staticmethod
    def prepare_payload(request: ChatCompletionRequest) -> Dict[str, Any]:
        payload = request.model_dump(exclude_none=True, exclude={"user"})
        payload["stream"] = True

        messages = payload.get("messages", [])
        if len(messages) == 1 and messages[0].get("role") == "user":
            system_msg = {"role": "system", "content": "You are a helpful assistant."}
            payload["messages"] = [system_msg] + messages

        for msg in payload.get("messages", []):
            if msg.get("role") == "system":
                msg["content"] = apply_keyword_replacement_to_system_message(msg.get("content"))

        return payload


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
