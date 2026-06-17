import json

from src.services.sse_stream import (
    OpenAICompatibilityConverter,
    format_sse_error,
    parse_sse_line,
    validate_and_fix_tool_call_args,
)


class TestFormatSseError:
    def test_basic_error(self):
        result = format_sse_error("test error", "test_type")
        assert result.startswith("data: ")
        assert result.endswith("\n\n")
        data = json.loads(result[6:].strip())
        assert data["error"]["message"] == "test error"
        assert data["error"]["type"] == "test_type"
        assert data["object"] == "chat.completion.chunk"

    def test_default_error_type(self):
        result = format_sse_error("oops")
        data = json.loads(result[6:].strip())
        assert data["error"]["type"] == "stream_error"


class TestParseSseLine:
    def test_valid_json(self):
        obj = {"choices": [{"delta": {"content": "hi"}}]}
        line = f"data: {json.dumps(obj)}"
        assert parse_sse_line(line) == obj

    def test_done(self):
        assert parse_sse_line("data: [DONE]") is None

    def test_no_prefix(self):
        assert parse_sse_line("not data") is None

    def test_invalid_json(self):
        assert parse_sse_line("data: {invalid") is None

    def test_empty_data(self):
        assert parse_sse_line("data: ") is None


class TestValidateAndFixToolCallArgs:
    def test_valid_json(self):
        assert validate_and_fix_tool_call_args('{"a": 1}') == '{"a": 1}'

    def test_empty_string(self):
        assert validate_and_fix_tool_call_args("") == "{}"

    def test_missing_closing_brace(self):
        result = validate_and_fix_tool_call_args('{"a": 1')
        assert json.loads(result) == {"a": 1}

    def test_multiple_objects(self):
        result = validate_and_fix_tool_call_args('{"a": 1}{"b": 2}')
        parsed = json.loads(result)
        assert "a" in parsed

    def test_completely_invalid(self):
        assert validate_and_fix_tool_call_args("not json at all") == "{}"


class TestOpenAICompatibilityConverter:
    def test_convert_tool_call_id(self):
        assert OpenAICompatibilityConverter.convert_tool_call_id("tooluse_abc") == "call_abc"

    def test_convert_tool_call_id_no_prefix(self):
        assert OpenAICompatibilityConverter.convert_tool_call_id("call_123") == "call_123"

    def test_convert_sse_chunk_no_tool_calls(self):
        chunk = {"choices": [{"delta": {"content": "hi"}}]}
        result = OpenAICompatibilityConverter.convert_sse_chunk_to_openai_format(chunk, {})
        assert result == chunk

    def test_convert_sse_chunk_with_tool_calls(self):
        chunk = {
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "id": "tooluse_test123",
                        "type": "function",
                        "function": {"name": "test_fn", "arguments": "{}"}
                    }]
                }
            }]
        }
        index_map: dict = {}
        result = OpenAICompatibilityConverter.convert_sse_chunk_to_openai_format(chunk, index_map)
        tc = result["choices"][0]["delta"]["tool_calls"][0]
        assert tc["id"] == "call_test123"
        assert tc["index"] == 0
        assert "tooluse_test123" in index_map
