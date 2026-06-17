import json
import time
import uuid
from typing import Any, Dict, Optional

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "*",
}


def format_sse_error(message: str, error_type: str = "stream_error") -> str:
    error_data = {
        "error": {"message": message, "type": error_type},
        "id": str(uuid.uuid4()),
        "created": int(time.time()),
        "object": "chat.completion.chunk",
    }
    return f'data: {json.dumps(error_data, ensure_ascii=False)}\n\n'


def parse_sse_line(line: str) -> Optional[Dict[str, Any]]:
    if not line.startswith("data: "):
        return None
    data = line[6:].strip()
    if not data or data == "[DONE]":
        return None
    try:
        return json.loads(data)
    except json.JSONDecodeError:
        return None


def validate_and_fix_tool_call_args(args: str) -> str:
    if not args:
        return "{}"
    args = args.strip()
    if args.count("}{") > 0:
        json_objects = []
        current_obj = ""
        brace_count = 0
        for char in args:
            current_obj += char
            if char == "{":
                brace_count += 1
            elif char == "}":
                brace_count -= 1
                if brace_count == 0 and current_obj.strip():
                    try:
                        json_objects.append(json.loads(current_obj.strip()))
                        current_obj = ""
                    except json.JSONDecodeError:
                        current_obj = ""
        if json_objects:
            return json.dumps(json_objects[0], ensure_ascii=False)
    try:
        json.loads(args)
        return args
    except json.JSONDecodeError:
        if not args.endswith("}") and args.count("{") > args.count("}"):
            args += "}"
        elif not args.endswith("]") and args.count("[") > args.count("]"):
            args += "]"
        try:
            json.loads(args)
            return args
        except json.JSONDecodeError:
            return "{}"


class OpenAICompatibilityConverter:
    @staticmethod
    def convert_tool_call_id(codebuddy_id: str) -> str:
        if codebuddy_id.startswith("tooluse_"):
            return f"call_{codebuddy_id[8:]}"
        return codebuddy_id

    @staticmethod
    def convert_sse_chunk_to_openai_format(
        chunk_data: Dict[str, Any], tool_call_index_map: Dict[str, int]
    ) -> Dict[str, Any]:
        if not chunk_data.get("choices"):
            return chunk_data
        choice = chunk_data["choices"][0]
        delta = choice.get("delta", {})
        tool_calls = delta.get("tool_calls", [])
        if not tool_calls:
            return chunk_data
        converted_tool_calls = []
        for tc in tool_calls:
            converted_tc = tc.copy()
            if tc.get("id"):
                original_id = tc["id"]
                converted_id = OpenAICompatibilityConverter.convert_tool_call_id(original_id)
                converted_tc["id"] = converted_id
                if original_id not in tool_call_index_map:
                    tool_call_index_map[original_id] = len(tool_call_index_map)
                converted_tc["index"] = tool_call_index_map[original_id]
            elif tool_call_index_map:
                converted_tc["index"] = max(tool_call_index_map.values())
            converted_tool_calls.append(converted_tc)
        converted_chunk = chunk_data.copy()
        converted_chunk["choices"][0]["delta"]["tool_calls"] = converted_tool_calls
        return converted_chunk
