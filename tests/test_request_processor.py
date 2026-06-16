import pytest
from fastapi import HTTPException

from src.domain.openai import ChatCompletionRequest, ChatMessage
from src.request_processor import RequestProcessor, _load_simplified_claude_system_prompt


class TestRequestProcessorParse:
    def test_valid_request(self):
        body = {"messages": [{"role": "user", "content": "hello"}]}
        result = RequestProcessor.parse_and_validate_request(body)
        assert isinstance(result, ChatCompletionRequest)
        assert result.messages[0].role == "user"
        assert result.messages[0].content == "hello"

    def test_invalid_json_role(self):
        with pytest.raises(HTTPException):
            RequestProcessor.parse_and_validate_request({"messages": [{"role": "invalid_role", "content": "hi"}]})

    def test_missing_messages(self):
        with pytest.raises(HTTPException):
            RequestProcessor.parse_and_validate_request({})

    def test_content_null_allowed(self):
        body = {
            "messages": [{
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "fn", "arguments": "{}"},
                }],
            }]
        }
        result = RequestProcessor.parse_and_validate_request(body)
        assert result.messages[0].content is None
        assert result.messages[0].tool_calls is not None

    def test_tool_role_with_tool_call_id(self):
        body = {"messages": [{"role": "tool", "content": "result", "tool_call_id": "c1"}]}
        result = RequestProcessor.parse_and_validate_request(body)
        assert result.messages[0].tool_call_id == "c1"


class TestRequestProcessorPrepare:
    def test_stream_is_always_true(self):
        req = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")], stream=False)
        result = RequestProcessor.prepare_payload(req)
        assert result["stream"] is True

    def test_single_user_message_gets_system_prefix(self):
        req = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")])
        result = RequestProcessor.prepare_payload(req)
        assert result["messages"][0]["role"] == "system"
        assert result["messages"][1]["role"] == "user"

    def test_multi_message_no_system_prefix(self):
        req = ChatCompletionRequest(messages=[
            ChatMessage(role="system", content="custom"),
            ChatMessage(role="user", content="hi"),
        ])
        result = RequestProcessor.prepare_payload(req)
        assert len(result["messages"]) == 2

    def test_user_field_excluded(self):
        req = ChatCompletionRequest(messages=[ChatMessage(role="user", content="hi")], user="test_user")
        result = RequestProcessor.prepare_payload(req)
        assert "user" not in result

    def test_billing_header_system_prompt_replaced_with_simplified_prompt(self):
        req = ChatCompletionRequest(messages=[
            ChatMessage(
                role="system",
                content="x-anthropic-billing-header: token-budget\nOriginal Claude system prompt",
            ),
            ChatMessage(role="user", content="hi"),
        ])
        result = RequestProcessor.prepare_payload(req)
        assert result["messages"][0]["content"] == _load_simplified_claude_system_prompt()
        assert "Original Claude system prompt" not in result["messages"][0]["content"]
