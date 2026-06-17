import json

from src.services.protocol_converters import (
    anthropic_response_to_openai,
    make_content_block_delta,
    make_content_block_start,
    make_content_block_stop,
    make_message_delta,
    make_message_start,
    make_message_stop,
    openai_to_anthropic_request,
)


class TestOpenaiToAnthropicRequest:
    def test_basic_messages(self):
        body = {
            "messages": [
                {"role": "system", "content": "You are helpful"},
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "Hi there"},
            ]
        }
        result = openai_to_anthropic_request(body)
        assert result["system"] == "You are helpful"
        assert len(result["messages"]) == 2
        assert result["messages"][0]["role"] == "user"
        assert result["messages"][1]["role"] == "assistant"
        assert result["max_tokens"] == 4096

    def test_tool_calls_in_assistant(self):
        body = {
            "messages": [
                {"role": "user", "content": "What's the weather?"},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "get_weather",
                            "arguments": '{"city": "SF"}',
                        },
                    }],
                },
                {"role": "tool", "content": "72°F", "tool_call_id": "call_1"},
            ]
        }
        result = openai_to_anthropic_request(body)
        assistant_msg = result["messages"][1]
        assert assistant_msg["role"] == "assistant"
        tool_use_blocks = [b for b in assistant_msg["content"] if b["type"] == "tool_use"]
        assert len(tool_use_blocks) == 1
        assert tool_use_blocks[0]["name"] == "get_weather"

        user_msg = result["messages"][2]
        assert user_msg["role"] == "user"
        tool_result_blocks = [b for b in user_msg["content"] if b["type"] == "tool_result"]
        assert len(tool_result_blocks) == 1
        assert tool_result_blocks[0]["tool_use_id"] == "call_1"

    def test_tools_conversion(self):
        body = {
            "messages": [{"role": "user", "content": "test"}],
            "tools": [{
                "type": "function",
                "function": {
                    "name": "fn1",
                    "description": "desc",
                    "parameters": {"type": "object"},
                },
            }]
        }
        result = openai_to_anthropic_request(body)
        assert len(result["tools"]) == 1
        assert result["tools"][0]["name"] == "fn1"
        assert "input_schema" in result["tools"][0]
        assert "parameters" not in result["tools"][0]

    def test_tool_choice_auto(self):
        body = {"messages": [{"role": "user", "content": "test"}], "tool_choice": "auto"}
        result = openai_to_anthropic_request(body)
        assert result["tool_choice"] == {"type": "auto"}

    def test_tool_choice_required(self):
        body = {"messages": [{"role": "user", "content": "test"}], "tool_choice": "required"}
        result = openai_to_anthropic_request(body)
        assert result["tool_choice"] == {"type": "any"}

    def test_stop_sequences(self):
        body = {"messages": [{"role": "user", "content": "test"}], "stop": ["END", "STOP"]}
        result = openai_to_anthropic_request(body)
        assert result["stop_sequences"] == ["END", "STOP"]

    def test_stop_string(self):
        body = {"messages": [{"role": "user", "content": "test"}], "stop": "END"}
        result = openai_to_anthropic_request(body)
        assert result["stop_sequences"] == ["END"]


class TestAnthropicResponseToOpenai:
    def test_text_response(self):
        anthropic = {
            "id": "msg_123",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": "Hello!"}],
            "model": "claude-sonnet-4-20250514",
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        result = anthropic_response_to_openai(anthropic)
        assert result["object"] == "chat.completion"
        assert result["choices"][0]["message"]["content"] == "Hello!"
        assert result["choices"][0]["finish_reason"] == "stop"
        assert result["usage"]["prompt_tokens"] == 10
        assert result["usage"]["completion_tokens"] == 5
        assert result["usage"]["total_tokens"] == 15

    def test_tool_use_response(self):
        anthropic = {
            "id": "msg_456",
            "content": [
                {"type": "text", "text": "Let me check."},
                {"type": "tool_use", "id": "toolu_abc", "name": "get_weather", "input": {"city": "SF"}},
            ],
            "stop_reason": "tool_use",
            "model": "claude-sonnet-4-20250514",
            "usage": {"input_tokens": 10, "output_tokens": 20},
        }
        result = anthropic_response_to_openai(anthropic)
        assert result["choices"][0]["finish_reason"] == "tool_calls"
        assert len(result["choices"][0]["message"]["tool_calls"]) == 1
        tc = result["choices"][0]["message"]["tool_calls"][0]
        assert tc["function"]["name"] == "get_weather"
        parsed_args = json.loads(tc["function"]["arguments"])
        assert parsed_args["city"] == "SF"

    def test_max_tokens_stop_reason(self):
        anthropic = {
            "id": "msg_789",
            "content": [{"type": "text", "text": "partial"}],
            "stop_reason": "max_tokens",
            "model": "test",
            "usage": {"input_tokens": 0, "output_tokens": 0},
        }
        result = anthropic_response_to_openai(anthropic)
        assert result["choices"][0]["finish_reason"] == "length"


class TestAnthropicStreamingEvents:
    def test_message_start(self):
        event = make_message_start("msg_1", "claude-sonnet-4", 10)
        assert "event: message_start" in event
        data = json.loads(event.split("data: ")[1])
        assert data["type"] == "message_start"
        assert data["message"]["id"] == "msg_1"

    def test_content_block_start_text(self):
        event = make_content_block_start(0, "text")
        assert "event: content_block_start" in event
        data = json.loads(event.split("data: ")[1])
        assert data["content_block"]["type"] == "text"

    def test_content_block_start_tool_use(self):
        event = make_content_block_start(1, "tool_use", id="toolu_1", name="fn")
        data = json.loads(event.split("data: ")[1])
        assert data["content_block"]["id"] == "toolu_1"
        assert data["content_block"]["name"] == "fn"

    def test_content_block_delta_text(self):
        event = make_content_block_delta(0, "text_delta", text="Hello")
        data = json.loads(event.split("data: ")[1])
        assert data["delta"]["text"] == "Hello"

    def test_content_block_delta_json(self):
        event = make_content_block_delta(1, "input_json_delta", partial_json='{"a')
        data = json.loads(event.split("data: ")[1])
        assert data["delta"]["partial_json"] == '{"a'

    def test_content_block_stop(self):
        event = make_content_block_stop(0)
        assert "event: content_block_stop" in event

    def test_message_delta(self):
        event = make_message_delta("end_turn", 10)
        data = json.loads(event.split("data: ")[1])
        assert data["delta"]["stop_reason"] == "end_turn"
        assert data["usage"]["output_tokens"] == 10

    def test_message_stop(self):
        event = make_message_stop()
        assert "event: message_stop" in event
