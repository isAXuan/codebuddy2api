"""
Anthropic Messages API Adapter

Converts between OpenAI Chat Completions format and Anthropic Messages API format.
The proxy accepts Anthropic-format requests, converts to CodeBuddy's internal format,
then converts responses back to Anthropic format.
"""
import json
import time
import uuid
from typing import Any, Dict, List, Optional


def openai_to_anthropic_request(openai_body: Dict[str, Any]) -> Dict[str, Any]:
    """Convert an OpenAI Chat Completions request body to Anthropic Messages format."""
    messages = openai_body.get("messages", [])

    system_content = None
    anthropic_messages: List[Dict[str, Any]] = []

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content")

        if role == "system":
            if content is not None:
                system_content = content
            continue

        if role == "tool":
            tool_result_blocks = []
            tool_call_id = msg.get("tool_call_id", "")
            tool_content = content if content is not None else ""
            if isinstance(tool_content, list):
                tool_result_blocks.extend(tool_content)
            else:
                tool_result_blocks.append({"type": "text", "text": str(tool_content)})
            tool_result_blocks = [
                b if b.get("type") == "tool_result" else
                {"type": "tool_result", "tool_use_id": tool_call_id, "content": b.get("text", str(b))}
                for b in tool_result_blocks
            ]
            if not any(b.get("type") == "tool_result" for b in tool_result_blocks):
                tool_result_blocks = [{
                    "type": "tool_result",
                    "tool_use_id": tool_call_id,
                    "content": str(tool_content),
                }]
            if anthropic_messages and anthropic_messages[-1]["role"] == "user":
                anthropic_messages[-1]["content"].extend(tool_result_blocks)
            else:
                anthropic_messages.append({"role": "user", "content": tool_result_blocks})
            continue

        if role == "assistant":
            content_blocks = []
            if content is not None and content != "":
                content_blocks.append({"type": "text", "text": str(content)})

            tool_calls = msg.get("tool_calls", [])
            for tc in tool_calls:
                tc_id = tc.get("id", f"toolu_{uuid.uuid4().hex[:24]}")
                func = tc.get("function", {})
                name = func.get("name", "")
                arguments = func.get("arguments", "{}")
                try:
                    input_obj = json.loads(arguments)
                except (json.JSONDecodeError, TypeError):
                    input_obj = {}
                content_blocks.append({
                    "type": "tool_use",
                    "id": tc_id,
                    "name": name,
                    "input": input_obj,
                })

            if not content_blocks:
                content_blocks.append({"type": "text", "text": ""})

            anthropic_messages.append({"role": "assistant", "content": content_blocks})
            continue

        if role == "user":
            if isinstance(content, list):
                anthropic_messages.append({"role": "user", "content": content})
            else:
                text = str(content) if content is not None else ""
                anthropic_messages.append({"role": "user", "content": text})
            continue

    anthropic_request: Dict[str, Any] = {
        "model": openai_body.get("model", "deepseek-v4-pro"),
        "messages": anthropic_messages,
        "max_tokens": openai_body.get("max_tokens", 4096),
    }

    if system_content is not None:
        anthropic_request["system"] = system_content

    if openai_body.get("temperature") is not None:
        anthropic_request["temperature"] = openai_body["temperature"]
    if openai_body.get("top_p") is not None:
        anthropic_request["top_p"] = openai_body["top_p"]
    if openai_body.get("top_k") is not None:
        anthropic_request["top_k"] = openai_body["top_k"]
    if openai_body.get("stop") is not None:
        stops = openai_body["stop"]
        if isinstance(stops, str):
            stops = [stops]
        anthropic_request["stop_sequences"] = stops
    if openai_body.get("stream") is not None:
        anthropic_request["stream"] = openai_body["stream"]

    tools = openai_body.get("tools")
    if tools:
        anthropic_tools = []
        for tool in tools:
            if tool.get("type") == "function":
                func = tool.get("function", {})
                anthropic_tools.append({
                    "name": func.get("name", ""),
                    "description": func.get("description", ""),
                    "input_schema": func.get("parameters", {"type": "object", "properties": {}}),
                })
            else:
                anthropic_tools.append(tool)
        anthropic_request["tools"] = anthropic_tools

    tool_choice = openai_body.get("tool_choice")
    if tool_choice is not None:
        if isinstance(tool_choice, str):
            if tool_choice == "auto":
                anthropic_request["tool_choice"] = {"type": "auto"}
            elif tool_choice == "required":
                anthropic_request["tool_choice"] = {"type": "any"}
            elif tool_choice == "none":
                pass
        elif isinstance(tool_choice, dict):
            if tool_choice.get("type") == "function":
                anthropic_request["tool_choice"] = {
                    "type": "tool",
                    "name": tool_choice.get("function", {}).get("name", ""),
                }
            else:
                anthropic_request["tool_choice"] = tool_choice

    metadata = openai_body.get("metadata")
    if metadata:
        anthropic_request["metadata"] = metadata
    elif openai_body.get("user"):
        anthropic_request["metadata"] = {"user_id": openai_body["user"]}

    return anthropic_request


def _map_finish_reason(reason: Optional[str]) -> str:
    mapping = {
        "end_turn": "stop",
        "max_tokens": "length",
        "tool_use": "tool_calls",
        "stop_sequence": "stop",
        "pause_turn": "stop",
        "refusal": "content_filter",
    }
    return mapping.get(reason or "", "stop")


def anthropic_response_to_openai(anthropic_body: Dict[str, Any]) -> Dict[str, Any]:
    """Convert an Anthropic Messages response to OpenAI Chat Completion format."""
    content_blocks = anthropic_body.get("content", [])
    text_parts = []
    tool_calls = []
    tool_call_index = 0

    for block in content_blocks:
        if block.get("type") == "text":
            text_parts.append(block.get("text", ""))
        elif block.get("type") == "tool_use":
            tool_calls.append({
                "id": block.get("id", f"call_{uuid.uuid4().hex[:24]}"),
                "type": "function",
                "function": {
                    "name": block.get("name", ""),
                    "arguments": json.dumps(block.get("input", {}), ensure_ascii=False),
                },
                "index": tool_call_index,
            })
            tool_call_index += 1

    text_content = "".join(text_parts) or None
    stop_reason = anthropic_body.get("stop_reason", "end_turn")

    message: Dict[str, Any] = {"role": "assistant", "content": text_content}
    if tool_calls:
        message["tool_calls"] = tool_calls

    usage = anthropic_body.get("usage", {})
    openai_usage = {
        "prompt_tokens": usage.get("input_tokens", 0),
        "completion_tokens": usage.get("output_tokens", 0),
        "total_tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
    }

    finish_reason = _map_finish_reason(stop_reason)
    if tool_calls:
        finish_reason = "tool_calls"

    return {
        "id": anthropic_body.get("id", f"chatcmpl-{uuid.uuid4().hex[:24]}"),
        "object": "chat.completion",
        "created": int(time.time()),
        "model": anthropic_body.get("model", "unknown"),
        "choices": [{
            "index": 0,
            "message": message,
            "finish_reason": finish_reason,
            "logprobs": None,
        }],
        "usage": openai_usage,
    }


def make_anthropic_error(error_type: str, message: str, status_code: int = 500) -> Dict[str, Any]:
    return {
        "type": "error",
        "error": {
            "type": error_type,
            "message": message,
        }
    }


# --- Anthropic streaming event builders ---

def make_message_start(message_id: str, model: str, input_tokens: int = 0) -> str:
    event_data = {
        "type": "message_start",
        "message": {
            "id": message_id,
            "type": "message",
            "role": "assistant",
            "content": [],
            "model": model,
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": input_tokens, "output_tokens": 0},
        }
    }
    return f"event: message_start\ndata: {json.dumps(event_data, ensure_ascii=False)}\n\n"


def make_content_block_start(index: int, block_type: str, **kwargs) -> str:
    content_block: Dict[str, Any] = {"type": block_type}
    if block_type == "text":
        content_block["text"] = ""
    elif block_type == "tool_use":
        content_block["id"] = kwargs.get("id", f"toolu_{uuid.uuid4().hex[:24]}")
        content_block["name"] = kwargs.get("name", "")
        content_block["input"] = {}

    event_data = {
        "type": "content_block_start",
        "index": index,
        "content_block": content_block,
    }
    return f"event: content_block_start\ndata: {json.dumps(event_data, ensure_ascii=False)}\n\n"


def make_content_block_delta(index: int, delta_type: str, text: str = "", partial_json: str = "") -> str:
    delta: Dict[str, Any] = {"type": delta_type}
    if delta_type == "text_delta":
        delta["text"] = text
    elif delta_type == "input_json_delta":
        delta["partial_json"] = partial_json

    event_data = {
        "type": "content_block_delta",
        "index": index,
        "delta": delta,
    }
    return f"event: content_block_delta\ndata: {json.dumps(event_data, ensure_ascii=False)}\n\n"


def make_content_block_stop(index: int) -> str:
    event_data = {"type": "content_block_stop", "index": index}
    return f"event: content_block_stop\ndata: {json.dumps(event_data, ensure_ascii=False)}\n\n"


def make_message_delta(stop_reason: str, output_tokens: int) -> str:
    event_data = {
        "type": "message_delta",
        "delta": {"stop_reason": stop_reason, "stop_sequence": None},
        "usage": {"output_tokens": output_tokens},
    }
    return f"event: message_delta\ndata: {json.dumps(event_data, ensure_ascii=False)}\n\n"


def make_message_stop() -> str:
    return "event: message_stop\ndata: {\"type\": \"message_stop\"}\n\n"


def make_ping() -> str:
    return "event: ping\ndata: {\"type\": \"ping\"}\n\n"
