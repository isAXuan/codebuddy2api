from src.providers.codebuddy.api_client import CodeBuddyAPIClient


class TestConvertOpenaiToCodebuddyMessages:
    def setup_method(self):
        self.client = CodeBuddyAPIClient()

    def test_single_user_message_gets_system_prefix(self):
        messages = [{"role": "user", "content": "hello"}]
        result = self.client.convert_openai_to_codebuddy_messages(messages)
        assert len(result) == 2
        assert result[0]["role"] == "system"
        assert result[1]["role"] == "user"

    def test_multi_message_no_prefix(self):
        messages = [
            {"role": "system", "content": "custom"},
            {"role": "user", "content": "hi"},
        ]
        result = self.client.convert_openai_to_codebuddy_messages(messages)
        assert len(result) == 2

    def test_tool_role_converted_to_user(self):
        messages = [{"role": "tool", "content": "result"}]
        result = self.client.convert_openai_to_codebuddy_messages(messages)
        assert result[-1]["role"] == "user"

    def test_error_messages_filtered(self):
        messages = [
            {"role": "assistant", "content": "Error: API error something"},
            {"role": "user", "content": "retry"},
        ]
        result = self.client.convert_openai_to_codebuddy_messages(messages)
        assert len(result) == 2
        assert result[0]["role"] == "system"
        assert result[1]["content"] == "retry"

    def test_stringified_json_content_parsed(self):
        messages = [
            {"role": "system", "content": "you are helpful"},
            {"role": "user", "content": '[{"type": "text", "text": "hi"}]'}
        ]
        result = self.client.convert_openai_to_codebuddy_messages(messages)
        user_msg = result[1]
        assert user_msg["role"] == "user"
        assert user_msg["content"] == "hi"


class TestGenerateCodebuddyHeaders:
    def setup_method(self):
        self.client = CodeBuddyAPIClient()

    def test_basic_headers(self):
        headers = self.client.generate_codebuddy_headers(
            bearer_token="test_token", user_id="user1"
        )
        assert headers["Authorization"] == "Bearer test_token"
        assert headers["X-User-Id"] == "user1"
        assert "Host" in headers
        assert "X-Domain" in headers

    def test_default_user_id_used(self):
        headers = self.client.generate_codebuddy_headers(bearer_token="tok")
        assert headers["X-User-Id"] is not None
        assert len(headers["X-User-Id"]) > 0

    def test_custom_conversation_ids(self):
        headers = self.client.generate_codebuddy_headers(
            bearer_token="tok",
            conversation_id="conv-1",
            conversation_request_id="req-1",
            conversation_message_id="msg-1",
            request_id="rid-1"
        )
        assert headers["X-Conversation-ID"] == "conv-1"
        assert headers["X-Conversation-Request-ID"] == "req-1"
        assert headers["X-Conversation-Message-ID"] == "msg-1"
        assert headers["X-Request-ID"] == "rid-1"
