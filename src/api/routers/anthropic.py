"""
Anthropic Messages API Router — /anthropic/v1/messages

Accepts Anthropic-format requests, proxies to CodeBuddy, returns Anthropic-format responses.
"""
import json
import uuid
from typing import Any, Dict, Optional, cast

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.api.deps import authenticate_anthropic, get_api_client, get_token_manager, get_usage_stats
from src.core.http_client import get_http_client
from src.core.logging import log_request, log_response, log_stream_chunk, logger
from src.providers.codebuddy.api_client import CodeBuddyAPIClient
from src.providers.codebuddy.token_manager import CodeBuddyTokenManager
from src.request_processor import CredentialManager  # shim re-export of ChatService.select_credential as static facade
from src.services.chat_service import (
    StreamResponseAggregator,
    _replace_billing_header_system_prompt,
    get_codebuddy_api_url,
)
from src.services.keyword_replacer import apply_keyword_replacement_to_system_message
from src.services.protocol_converters import (
    make_anthropic_error,
    make_content_block_delta,
    make_content_block_start,
    make_content_block_stop,
    make_message_delta,
    make_message_start,
    make_message_stop,
)
from src.services.sse_stream import SSE_HEADERS, parse_sse_line
from src.services.stats import UsageStatsManager

router = APIRouter()


def _anthropic_error_response(status_code: int, error_type: str, message: str) -> JSONResponse:
    body = make_anthropic_error(error_type, message, status_code)
    return JSONResponse(status_code=status_code, content=body)


def _prepare_codebuddy_payload(anthropic_body: Dict[str, Any]) -> Dict[str, Any]:
    """Convert an Anthropic Messages request to CodeBuddy's internal format (which is OpenAI-like)."""
    messages = anthropic_body.get("messages", [])
    system_prompt = anthropic_body.get("system")

    openai_messages = []

    if system_prompt:
        if isinstance(system_prompt, str):
            openai_messages.append({"role": "system", "content": _replace_billing_header_system_prompt(system_prompt)})
        elif isinstance(system_prompt, list):
            text_parts = []
            for block in system_prompt:
                if isinstance(block, dict) and block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
            if text_parts:
                openai_messages.append({
                    "role": "system",
                    "content": _replace_billing_header_system_prompt("\n".join(text_parts)),
                })

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content")

        if role == "user":
            if isinstance(content, list):
                text_parts = []
                tool_results = []
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "tool_result":
                            tool_results.append(block)
                        elif block.get("type") == "text":
                            text_parts.append(block.get("text", ""))
                        else:
                            text_parts.append(json.dumps(block, ensure_ascii=False))
                    elif isinstance(block, str):
                        text_parts.append(block)

                if tool_results:
                    for tr in tool_results:
                        tr_content = tr.get("content", "")
                        if isinstance(tr_content, list):
                            tr_text = " ".join(
                                b.get("text", "") for b in tr_content if isinstance(b, dict) and b.get("type") == "text"
                            )
                        else:
                            tr_text = str(tr_content)
                        openai_messages.append({
                            "role": "tool",
                            "content": tr_text,
                            "tool_call_id": tr.get("tool_use_id", ""),
                        })
                    if text_parts:
                        openai_messages.append({"role": "user", "content": "\n".join(text_parts)})
                else:
                    openai_messages.append({"role": "user", "content": "\n".join(text_parts)})
            else:
                openai_messages.append({"role": "user", "content": str(content) if content is not None else ""})

        elif role == "assistant":
            if isinstance(content, list):
                text_parts = []
                tool_calls = []
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            text_parts.append(block.get("text", ""))
                        elif block.get("type") == "tool_use":
                            tool_calls.append({
                                "id": block.get("id", f"call_{uuid.uuid4().hex[:8]}"),
                                "type": "function",
                                "function": {
                                    "name": block.get("name", ""),
                                    "arguments": json.dumps(block.get("input", {}), ensure_ascii=False),
                                },
                            })

                msg_dict: Dict[str, Any] = {
                    "role": "assistant",
                    "content": "\n".join(text_parts) if text_parts else None,
                }
                if tool_calls:
                    msg_dict["tool_calls"] = tool_calls
                openai_messages.append(msg_dict)
            else:
                openai_messages.append({"role": "assistant", "content": str(content) if content is not None else ""})

    payload: Dict[str, Any] = {
        "model": anthropic_body.get("model", "deepseek-v4-pro"),
        "messages": openai_messages,
        "stream": True,
    }

    if anthropic_body.get("max_tokens") is not None:
        payload["max_tokens"] = anthropic_body["max_tokens"]
    if anthropic_body.get("temperature") is not None:
        payload["temperature"] = anthropic_body["temperature"]
    if anthropic_body.get("top_p") is not None:
        payload["top_p"] = anthropic_body["top_p"]
    if anthropic_body.get("stop_sequences"):
        payload["stop"] = anthropic_body["stop_sequences"]

    tools = anthropic_body.get("tools")
    if tools:
        openai_tools = []
        for tool in tools:
            if "input_schema" in tool:
                openai_tools.append({
                    "type": "function",
                    "function": {
                        "name": tool.get("name", ""),
                        "description": tool.get("description", ""),
                        "parameters": tool.get("input_schema", {}),
                    },
                })
            else:
                openai_tools.append(tool)
        payload["tools"] = openai_tools

    tool_choice = anthropic_body.get("tool_choice")
    if tool_choice:
        if isinstance(tool_choice, dict):
            tc_type = tool_choice.get("type")
            if tc_type == "auto":
                payload["tool_choice"] = "auto"
            elif tc_type == "any":
                payload["tool_choice"] = "required"
            elif tc_type == "tool":
                payload["tool_choice"] = {
                    "type": "function",
                    "function": {"name": tool_choice.get("name", "")},
                }

    for msg in payload.get("messages", []):
        if msg.get("role") == "system":
            msg["content"] = _replace_billing_header_system_prompt(msg.get("content"))
            msg["content"] = apply_keyword_replacement_to_system_message(msg.get("content"))

    return payload


@router.post("/v1/messages")
async def create_message(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="x-api-key"),
    anthropic_version: Optional[str] = Header(None, alias="anthropic-version"),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
    api_client: CodeBuddyAPIClient = Depends(get_api_client),
    usage_stats: UsageStatsManager = Depends(get_usage_stats),
    _token: str = Depends(authenticate_anthropic),
):
    try:
        try:
            anthropic_body = await request.json()
        except Exception as e:
            return _anthropic_error_response(400, "invalid_request_error", f"Invalid JSON: {str(e)}")

        if not anthropic_body.get("messages"):
            return _anthropic_error_response(400, "invalid_request_error", "messages is required")
        if anthropic_body.get("max_tokens") is None and not anthropic_body.get("stream"):
            return _anthropic_error_response(
                400, "invalid_request_error",
                "max_tokens is required for non-streaming requests"
            )

        credential = await CredentialManager.get_valid_credential(token_manager)

        headers = api_client.generate_codebuddy_headers(
            bearer_token=cast(str, credential.get('bearer_token')),
            user_id=cast(Optional[str], credential.get('user_id')),
        )

        payload = _prepare_codebuddy_payload(anthropic_body)
        usage_stats.record_model_usage(payload.get("model", "unknown"))

        is_stream = anthropic_body.get("stream", False)
        model = anthropic_body.get("model", "unknown")

        log_request("anthropic", payload, model, is_stream)

        if is_stream:
            return await _handle_anthropic_stream(payload, headers, anthropic_body.get("model", "unknown"))
        else:
            result = await _handle_anthropic_non_stream(payload, headers)
            result_body = (
                result.body.decode("utf-8", errors="replace")
                if isinstance(result.body, bytes)
                else str(result.body)
            )
            log_response("anthropic", model, False, "ok", body=result_body)
            return result

    except HTTPException as e:
        log_response("anthropic", "unknown", False, "error", error=str(e.detail))
        return _anthropic_error_response(e.status_code, "server_error", str(e.detail))
    except Exception as e:
        logger.error(f"Anthropic messages error: {e}")
        log_response("anthropic", "unknown", False, "error", error=str(e))
        return _anthropic_error_response(500, "server_error", str(e))


async def _handle_anthropic_non_stream(payload: Dict[str, Any], headers: Dict[str, str]) -> JSONResponse:
    try:
        client = await get_http_client()
        async with client.stream("POST", get_codebuddy_api_url(), json=payload, headers=headers) as response:
            if response.status_code != 200:
                error_text = await response.aread()
                error_msg = error_text.decode("utf-8", errors="ignore")
                return _anthropic_error_response(response.status_code, "upstream_error", error_msg)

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

            openai_response = aggregator.finalize()
            anthropic_response = _openai_response_to_anthropic(openai_response)
            return JSONResponse(content=anthropic_response)

    except Exception as e:
        logger.error(f"Anthropic non-stream error: {e}")
        return _anthropic_error_response(500, "server_error", str(e))


def _openai_response_to_anthropic(openai_resp: Dict[str, Any]) -> Dict[str, Any]:
    """Convert OpenAI Chat Completion response to Anthropic Messages response format."""
    choices = openai_resp.get("choices", [])
    if not choices:
        return {
            "id": f"msg_{uuid.uuid4().hex[:24]}",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": ""}],
            "model": "unknown",
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 0, "output_tokens": 0},
        }

    choice = choices[0]
    message = choice.get("message", {})
    content_text = message.get("content")
    tool_calls = message.get("tool_calls", [])
    finish_reason = choice.get("finish_reason", "stop")

    content_blocks = []

    if content_text:
        content_blocks.append({"type": "text", "text": content_text})

    for tc in tool_calls:
        func = tc.get("function", {})
        try:
            input_obj = json.loads(func.get("arguments", "{}"))
        except (json.JSONDecodeError, TypeError):
            input_obj = {}
        content_blocks.append({
            "type": "tool_use",
            "id": tc.get("id", f"toolu_{uuid.uuid4().hex[:24]}"),
            "name": func.get("name", ""),
            "input": input_obj,
        })

    if not content_blocks:
        content_blocks.append({"type": "text", "text": ""})

    stop_reason_map = {
        "stop": "end_turn",
        "length": "max_tokens",
        "tool_calls": "tool_use",
        "content_filter": "refusal",
    }
    stop_reason = stop_reason_map.get(finish_reason, "end_turn")

    usage = openai_resp.get("usage", {})
    input_tokens = usage.get("prompt_tokens", 0)
    output_tokens = usage.get("completion_tokens", 0)

    return {
        "id": openai_resp.get("id", f"msg_{uuid.uuid4().hex[:24]}").replace("chatcmpl-", "msg_"),
        "type": "message",
        "role": "assistant",
        "content": content_blocks,
        "model": openai_resp.get("model", "unknown"),
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
    }


async def _handle_anthropic_stream(
    payload: Dict[str, Any], headers: Dict[str, str], model: str
) -> StreamingResponse:
    async def stream_anthropic():
        client = await get_http_client()
        message_id = f"msg_{uuid.uuid4().hex[:24]}"
        output_tokens = 0

        async with client.stream("POST", get_codebuddy_api_url(), json=payload, headers=headers) as response:
            if response.status_code != 200:
                error_text = await response.aread()
                error_msg = error_text.decode("utf-8", errors="ignore")
                err = make_anthropic_error("upstream_error", error_msg)
                yield f"event: error\ndata: {json.dumps(err)}\n\n"
                return

            yield make_message_start(message_id, model)
            log_stream_chunk("anthropic", make_message_start(message_id, model).rstrip())

            buffer = ""
            content_block_index = 0
            text_block_open = False
            tool_block_open = False
            tool_call_index_map: Dict[str, int] = {}

            from .sse_utils import OpenAICompatibilityConverter

            async for chunk in response.aiter_text(chunk_size=8192):
                if not chunk:
                    continue
                buffer += chunk

                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)

                    if not line.strip() or line.startswith(":") or "[DONE]" in line:
                        continue

                    parsed = parse_sse_line(line)
                    if not parsed:
                        continue

                    converted = OpenAICompatibilityConverter.convert_sse_chunk_to_openai_format(
                        parsed, tool_call_index_map
                    )

                    choices = converted.get("choices", [])
                    if not choices:
                        continue

                    choice = choices[0]
                    delta = choice.get("delta", {})
                    finish_reason = choice.get("finish_reason")

                    delta_content = delta.get("content")
                    if delta_content:
                        if not text_block_open:
                            evt = make_content_block_start(content_block_index, "text")
                            yield evt
                            log_stream_chunk("anthropic", evt.rstrip())
                            text_block_open = True

                        evt = make_content_block_delta(
                            content_block_index, "text_delta", text=delta_content
                        )
                        yield evt
                        log_stream_chunk("anthropic", evt.rstrip())
                        output_tokens += 1

                    delta_tool_calls = delta.get("tool_calls", [])
                    for tc in delta_tool_calls:
                        tc_id = tc.get("id")

                        if tc_id:
                            if tool_block_open:
                                evt = make_content_block_stop(content_block_index)
                                yield evt
                                log_stream_chunk("anthropic", evt.rstrip())
                                content_block_index += 1
                                tool_block_open = False

                            if text_block_open:
                                evt = make_content_block_stop(content_block_index)
                                yield evt
                                log_stream_chunk("anthropic", evt.rstrip())
                                content_block_index += 1
                                text_block_open = False

                            func = tc.get("function", {})
                            evt = make_content_block_start(
                                content_block_index, "tool_use",
                                id=tc_id, name=func.get("name", ""),
                            )
                            yield evt
                            log_stream_chunk("anthropic", evt.rstrip())
                            tool_block_open = True
                            output_tokens += 1

                        func = tc.get("function", {})
                        if func.get("arguments"):
                            if not tool_block_open:
                                evt = make_content_block_start(
                                    content_block_index, "tool_use",
                                    id=f"toolu_{uuid.uuid4().hex[:8]}",
                                    name="",
                                )
                                yield evt
                                log_stream_chunk("anthropic", evt.rstrip())
                                tool_block_open = True
                            evt = make_content_block_delta(
                                content_block_index, "input_json_delta",
                                partial_json=func["arguments"],
                            )
                            yield evt
                            log_stream_chunk("anthropic", evt.rstrip())

                    if finish_reason:
                        if text_block_open:
                            evt = make_content_block_stop(content_block_index)
                            yield evt
                            log_stream_chunk("anthropic", evt.rstrip())
                            text_block_open = False
                            content_block_index += 1
                        if tool_block_open:
                            evt = make_content_block_stop(content_block_index)
                            yield evt
                            log_stream_chunk("anthropic", evt.rstrip())
                            tool_block_open = False
                            content_block_index += 1

                        stop_reason_map = {
                            "stop": "end_turn",
                            "length": "max_tokens",
                            "tool_calls": "tool_use",
                            "content_filter": "refusal",
                        }
                        stop_reason = stop_reason_map.get(finish_reason, "end_turn")
                        evt = make_message_delta(stop_reason, output_tokens)
                        yield evt
                        log_stream_chunk("anthropic", evt.rstrip())
                        evt = make_message_stop()
                        yield evt
                        log_stream_chunk("anthropic", evt.rstrip())

        if text_block_open:
            yield make_content_block_stop(content_block_index)
        if tool_block_open:
            yield make_content_block_stop(content_block_index)

    return StreamingResponse(
        stream_anthropic(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
