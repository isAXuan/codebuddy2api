"""Chat completions orchestration.

Per docs/structure-refactor/03-key-splits.md §3, this module merges:
  - the static-method classes ``RequestProcessor`` and ``CredentialManager``
    (formerly src/request_processor.py)
  - the per-request ``CodeBuddyStreamService`` (formerly src/stream_handler.py)

into a single ``ChatService`` use-case class. It is **stateless** and
instantiated per request via FastAPI ``Depends(get_chat_service)``.
``StreamResponseAggregator`` (per-request mutable state) is still
constructed inside the streaming/blocking methods, never on
``self.__init__``.

The original SSE primitives (``SSEConnectionManager``,
``StreamResponseAggregator``, ``get_codebuddy_api_url``) and the prompt
helpers are kept here as the canonical home; stream_handler.py and
request_processor.py become backward-compat shims re-exporting them.
"""
import asyncio
import json
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

import httpx
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from src.core.config import get_codebuddy_api_endpoint
from src.core.http_client import get_http_client
from src.core.logging import log_stream_chunk, logger
from src.domain.openai import ChatCompletionRequest, OpenAIError, OpenAIErrorResponse
from src.providers.codebuddy.api_client import CodeBuddyAPIClient
from src.providers.codebuddy.token_manager import CodeBuddyTokenManager
from src.services.keyword_replacer import apply_keyword_replacement_to_system_message
from src.services.sse_stream import (
    SSE_HEADERS,
    OpenAICompatibilityConverter,
    format_sse_error,
    parse_sse_line,
    validate_and_fix_tool_call_args,
)
from src.services.stats import UsageStatsManager

# ---------------------------------------------------------------------------
# URL + prompt helpers
# ---------------------------------------------------------------------------

def get_codebuddy_api_url() -> str:
    return f"{get_codebuddy_api_endpoint()}/v2/chat/completions"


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


# ---------------------------------------------------------------------------
# OpenAI error JSON helper
# ---------------------------------------------------------------------------

def _make_openai_error_json(
    status_code: int, message: str, error_type: str = "server_error"
) -> str:
    body = OpenAIErrorResponse(
        error=OpenAIError(message=message, type=error_type, code=str(status_code))
    )
    return json.dumps(body.model_dump(exclude_none=True))


# ---------------------------------------------------------------------------
# SSE connection manager — module-level singleton.
# Shared safely because the class holds no mutable state, only the
# (max_retries, retry_delay) configuration.
# ---------------------------------------------------------------------------

class SSEConnectionManager:
    def __init__(self, max_retries: int = 3, retry_delay: float = 1.0):
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    async def stream_with_retry(self, stream_func, *args, **kwargs):
        for attempt in range(self.max_retries + 1):
            try:
                async for chunk in stream_func(*args, **kwargs):
                    yield chunk
                break
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                if attempt < self.max_retries:
                    wait_time = self.retry_delay * (2 ** attempt)
                    logger.warning(
                        f"Connection failed, retrying in {wait_time}s "
                        f"(attempt {attempt + 1}): {e}"
                    )
                    yield format_sse_error(
                        f"Connection lost, retrying in {wait_time}s... "
                        f"(attempt {attempt + 1})",
                        "connection_retry",
                    )
                    await asyncio.sleep(wait_time)
                    continue
                logger.error(
                    f"Connection failed after {self.max_retries} retries: {e}"
                )
                yield format_sse_error(
                    f"Connection failed after {self.max_retries} retries: "
                    f"{str(e)}",
                    "connection_failed",
                )
                raise
            except Exception as e:
                logger.error(f"Stream error: {e}")
                yield format_sse_error(f"Stream error: {str(e)}", "stream_error")
                raise


_connection_manager = SSEConnectionManager(max_retries=3, retry_delay=1.0)


# ---------------------------------------------------------------------------
# Per-request stream aggregator
# ---------------------------------------------------------------------------

class StreamResponseAggregator:
    """Holds **per-request** mutable state — must be constructed fresh on
    every call. Concurrent requests must NOT share an aggregator (the
    tool_call_map field would be cross-contaminated)."""

    def __init__(self):
        self.data = {
            "id": None,
            "model": None,
            "content": "",
            "tool_calls": [],
            "finish_reason": None,
            "usage": None,
            "system_fingerprint": None,
        }
        self.tool_call_map: Dict[str, Dict[str, Any]] = {}
        self.tool_call_order: List[str] = []
        self.current_tool_id = None

    def process_chunk(self, obj: Dict[str, Any]):
        self.data["id"] = self.data["id"] or obj.get("id")
        self.data["model"] = self.data["model"] or obj.get("model")
        self.data["system_fingerprint"] = (
            obj.get("system_fingerprint") or self.data["system_fingerprint"]
        )

        if obj.get("usage"):
            self.data["usage"] = obj.get("usage")

        choices = obj.get("choices", [])
        if not choices:
            return

        choice = choices[0]
        if choice.get("finish_reason"):
            self.data["finish_reason"] = choice.get("finish_reason")

        delta = choice.get("delta", {})

        if delta.get("content"):
            self.data["content"] += delta.get("content")

        if delta.get("tool_calls"):
            self._process_tool_calls(delta.get("tool_calls"))

    def _process_tool_calls(self, tool_calls: List[Dict[str, Any]]):
        for tc in tool_calls:
            tool_id = tc.get("id")

            if tool_id:
                if tool_id not in self.tool_call_map:
                    self.tool_call_map[tool_id] = {
                        "id": tool_id,
                        "type": tc.get("type", "function"),
                        "function": {"name": "", "arguments": ""},
                    }
                    self.tool_call_order.append(tool_id)
                    self.current_tool_id = tool_id
                else:
                    self.current_tool_id = tool_id

                if tc.get("type"):
                    self.tool_call_map[tool_id]["type"] = tc.get("type")

                func = tc.get("function", {})
                if func.get("name"):
                    self.tool_call_map[tool_id]["function"]["name"] = func.get("name")
                if func.get("arguments"):
                    self.tool_call_map[tool_id]["function"]["arguments"] += func.get(
                        "arguments"
                    )

            elif self.current_tool_id and self.current_tool_id in self.tool_call_map:
                func = tc.get("function", {})
                if func.get("name"):
                    self.tool_call_map[self.current_tool_id]["function"]["name"] = (
                        func.get("name")
                    )
                if func.get("arguments"):
                    self.tool_call_map[self.current_tool_id]["function"][
                        "arguments"
                    ] += func.get("arguments")

    def finalize(self) -> Dict[str, Any]:
        if self.tool_call_map:
            self.data["tool_calls"] = []
            for tool_id in self.tool_call_order:
                if tool_id in self.tool_call_map:
                    tc = self.tool_call_map[tool_id]
                    tc["function"]["arguments"] = validate_and_fix_tool_call_args(
                        tc["function"]["arguments"]
                    )
                    self.data["tool_calls"].append(tc)

        final_message: Dict[str, Any] = {
            "role": "assistant",
            "content": self.data["content"] or None,
        }
        if self.data["tool_calls"]:
            final_message["tool_calls"] = self.data["tool_calls"]

        finish_reason = (
            "tool_calls"
            if self.data["tool_calls"]
            else (self.data["finish_reason"] or "stop")
        )

        final_response: Dict[str, Any] = {
            "id": self.data["id"] or f"chatcmpl-{uuid.uuid4().hex[:24]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": self.data["model"] or "unknown",
            "choices": [
                {
                    "index": 0,
                    "message": final_message,
                    "finish_reason": finish_reason,
                    "logprobs": None,
                }
            ],
            "usage": self.data["usage"]
            or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }

        if self.data["system_fingerprint"]:
            final_response["system_fingerprint"] = self.data["system_fingerprint"]

        return final_response


# ---------------------------------------------------------------------------
# ChatService — the merged use-case orchestrator
# ---------------------------------------------------------------------------

class ChatService:
    """Stateless orchestrator for OpenAI-style /v1/chat/completions.

    Composition rather than inheritance: ChatService holds references to the
    long-lived singletons (token_manager, api_client, stats) but does not
    cache any per-request state itself. ``StreamResponseAggregator`` is
    always constructed inside ``_handle_streaming`` / ``_handle_blocking``,
    never on ``self``.
    """

    def __init__(
        self,
        token_manager: CodeBuddyTokenManager,
        api_client: CodeBuddyAPIClient,
        stats: UsageStatsManager,
    ):
        self._token_manager = token_manager
        self._api_client = api_client
        self._stats = stats

    # ---------- request prep ----------

    @staticmethod
    def parse_request(raw_body: Dict[str, Any]) -> ChatCompletionRequest:
        try:
            return ChatCompletionRequest(**raw_body)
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

    def record_model_usage(self, model: str) -> None:
        self._stats.record_model_usage(model)

    # ---------- public dispatch ----------

    async def dispatch(
        self,
        chat_request: ChatCompletionRequest,
        payload: Dict[str, Any],
        headers: Dict[str, str],
    ):
        """Run a prepared chat request and return the appropriate response.

        Streaming returns a ``StreamingResponse``; non-streaming returns the
        completed dict ready to be JSON-serialised by FastAPI.
        """
        if chat_request.stream:
            return await self._handle_streaming(payload, headers)
        return await self._handle_blocking(payload, headers)

    # ---------- credential ----------

    async def select_credential(self) -> Dict[str, Any]:
        try:
            credential = await self._token_manager.get_next_credential()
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

    # ---------- error mapping ----------

    @staticmethod
    def _handle_api_error(status_code: int, error_msg: str) -> None:
        if status_code == 401:
            raise HTTPException(
                status_code=401, detail="CodeBuddy API authentication failed"
            )
        if status_code == 429:
            raise HTTPException(
                status_code=429, detail="CodeBuddy API rate limit exceeded"
            )
        if status_code >= 500:
            raise HTTPException(
                status_code=502, detail="CodeBuddy API server error"
            )
        raise HTTPException(
            status_code=status_code, detail=f"CodeBuddy API error: {error_msg}"
        )

    # ---------- streaming ----------

    async def _handle_streaming(
        self, payload: Dict[str, Any], headers: Dict[str, str]
    ) -> StreamingResponse:
        async def stream_core():
            client = await get_http_client()
            async with client.stream(
                "POST", get_codebuddy_api_url(), json=payload, headers=headers
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    error_msg = error_text.decode("utf-8", errors="ignore")
                    yield (
                        f"data: {_make_openai_error_json(response.status_code, error_msg, 'upstream_error')}"
                        "\n\n"
                    )
                    return

                buffer = ""
                tool_call_index_map: Dict[str, int] = {}

                async for chunk in response.aiter_text(chunk_size=8192):
                    if not chunk:
                        continue

                    buffer += chunk

                    while "\n" in buffer:
                        line, buffer = buffer.split("\n", 1)

                        if not line.strip() or line.startswith(":"):
                            continue

                        if "[DONE]" in line:
                            log_stream_chunk("openai", "data: [DONE]")
                            yield "data: [DONE]\n\n"
                            return

                        chunk_data = parse_sse_line(line)
                        if chunk_data:
                            converted_chunk = (
                                OpenAICompatibilityConverter
                                .convert_sse_chunk_to_openai_format(
                                    chunk_data, tool_call_index_map
                                )
                            )

                            if "id" not in converted_chunk:
                                converted_chunk["id"] = (
                                    f"chatcmpl-{uuid.uuid4().hex[:24]}"
                                )
                            if "created" not in converted_chunk:
                                converted_chunk["created"] = int(time.time())

                            converted_line = (
                                f"data: {json.dumps(converted_chunk, ensure_ascii=False)}\n\n"
                            )
                            log_stream_chunk("openai", converted_line.rstrip())
                            yield converted_line

                if buffer.strip():
                    chunk_data = parse_sse_line(buffer.strip())
                    if chunk_data:
                        converted_chunk = (
                            OpenAICompatibilityConverter
                            .convert_sse_chunk_to_openai_format(
                                chunk_data, tool_call_index_map
                            )
                        )
                        if "id" not in converted_chunk:
                            converted_chunk["id"] = (
                                f"chatcmpl-{uuid.uuid4().hex[:24]}"
                            )
                        if "created" not in converted_chunk:
                            converted_chunk["created"] = int(time.time())

                        converted_line = (
                            f"data: {json.dumps(converted_chunk, ensure_ascii=False)}\n\n"
                        )
                        log_stream_chunk("openai", converted_line.rstrip())
                        yield converted_line

        async def stream_with_retry():
            async for chunk in _connection_manager.stream_with_retry(stream_core):
                yield chunk

        return StreamingResponse(
            stream_with_retry(), media_type="text/event-stream", headers=SSE_HEADERS
        )

    # ---------- non-streaming ----------

    async def _handle_blocking(
        self, payload: Dict[str, Any], headers: Dict[str, str]
    ) -> Dict[str, Any]:
        try:
            client = await get_http_client()
            async with client.stream(
                "POST", get_codebuddy_api_url(), json=payload, headers=headers
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    error_msg = error_text.decode("utf-8", errors="ignore")
                    self._handle_api_error(response.status_code, error_msg)

                # per-request aggregator — see class docstring
                aggregator = StreamResponseAggregator()
                buffer = ""

                async for chunk in response.aiter_text(chunk_size=8192):
                    if not chunk:
                        continue
                    buffer += chunk
                    while "\n" in buffer:
                        line, buffer = buffer.split("\n", 1)
                        obj = parse_sse_line(line)
                        if obj:
                            aggregator.process_chunk(obj)

                if buffer.strip():
                    obj = parse_sse_line(buffer.strip())
                    if obj:
                        aggregator.process_chunk(obj)

                return aggregator.finalize()

        except httpx.TimeoutException:
            logger.error("CodeBuddy API timeout")
            raise HTTPException(status_code=504, detail="CodeBuddy API timeout")
        except httpx.NetworkError as e:
            logger.error(f"Network error: {e}")
            raise HTTPException(status_code=502, detail=f"Network error: {str(e)}")
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Request error: {e}")
            raise HTTPException(status_code=500, detail=f"Request error: {str(e)}")
