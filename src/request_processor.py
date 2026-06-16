from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

from fastapi import HTTPException

from .core.logging import logger
from .domain.openai import ChatCompletionRequest
from .keyword_replacer import apply_keyword_replacement_to_system_message
from .providers.codebuddy.token_manager import CodeBuddyTokenManager

_BILLING_HEADER_PREFIX = "x-anthropic-billing-header"
_SIMPLIFIED_CLAUDE_SYSTEM_PROMPT_PATH = (
    Path(__file__).parent / "prompts" / "simplified_claude_system_prompt_v2.txt"
)
assert (
    _SIMPLIFIED_CLAUDE_SYSTEM_PROMPT_PATH.exists()
), "SIMPLIFIED_CLAUDE_SYSTEM_PROMPT_PATH 不存在!"


@lru_cache(maxsize=1)
def _load_simplified_claude_system_prompt() -> str:
    return _SIMPLIFIED_CLAUDE_SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


def _replace_billing_header_system_prompt(content: Any) -> Any:
    if not isinstance(content, str):
        return content
    if content.lstrip().lower().startswith(_BILLING_HEADER_PREFIX):
        logger.debug(
            "Replacing x-anthropic-billing-header system message with {}; original_length={}",
            _SIMPLIFIED_CLAUDE_SYSTEM_PROMPT_PATH.name,
            len(content),
        )
        return _load_simplified_claude_system_prompt()
    if content.lstrip().startswith(
        "You are a Claude agent, built on Anthropic's Claude Agent SDK."
    ):
        logger.debug(
            "Replacing Claude agent system message with {}; original_length={}",
            _SIMPLIFIED_CLAUDE_SYSTEM_PROMPT_PATH.name,
            len(content),
        )
        return _load_simplified_claude_system_prompt()
    return content


class RequestProcessor:
    @staticmethod
    def parse_and_validate_request(
        request_body: Dict[str, Any],
    ) -> ChatCompletionRequest:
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
                msg["content"] = _replace_billing_header_system_prompt(
                    msg.get("content")
                )
                msg["content"] = apply_keyword_replacement_to_system_message(
                    msg.get("content")
                )

        return payload


class CredentialManager:
    @staticmethod
    async def get_valid_credential(
        token_manager: CodeBuddyTokenManager,
    ) -> Dict[str, Any]:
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
            logger.error(f"Credential retrieval failed: {e}")
            raise HTTPException(status_code=401, detail="Credential retrieval failed")
