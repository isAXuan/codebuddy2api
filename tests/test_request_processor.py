import pytest
from fastapi import HTTPException

from src.request_processor import RequestProcessor


class TestRequestProcessorValidate:
    def test_valid_request(self):
        body = {"messages": [{"role": "user", "content": "hello"}]}
        RequestProcessor.validate_request(body)

    def test_missing_messages(self):
        with pytest.raises(HTTPException) as exc_info:
            RequestProcessor.validate_request({})
        assert exc_info.value.status_code == 400

    def test_empty_messages(self):
        with pytest.raises(HTTPException) as exc_info:
            RequestProcessor.validate_request({"messages": []})
        assert exc_info.value.status_code == 400

    def test_message_missing_role(self):
        with pytest.raises(HTTPException) as exc_info:
            RequestProcessor.validate_request({"messages": [{"content": "hi"}]})
        assert exc_info.value.status_code == 400

    def test_message_missing_content(self):
        with pytest.raises(HTTPException) as exc_info:
            RequestProcessor.validate_request({"messages": [{"role": "user"}]})
        assert exc_info.value.status_code == 400

    def test_non_dict_body(self):
        with pytest.raises(HTTPException) as exc_info:
            RequestProcessor.validate_request("not a dict")
        assert exc_info.value.status_code == 400


class TestRequestProcessorPrepare:
    def test_stream_is_always_true(self):
        body = {"messages": [{"role": "user", "content": "hi"}], "stream": False}
        result = RequestProcessor.prepare_payload(body)
        assert result["stream"] is True

    def test_single_user_message_gets_system_prefix(self):
        body = {"messages": [{"role": "user", "content": "hi"}]}
        result = RequestProcessor.prepare_payload(body)
        assert result["messages"][0]["role"] == "system"
        assert result["messages"][1]["role"] == "user"

    def test_multi_message_no_system_prefix(self):
        body = {
            "messages": [
                {"role": "system", "content": "custom"},
                {"role": "user", "content": "hi"},
            ]
        }
        result = RequestProcessor.prepare_payload(body)
        assert len(result["messages"]) == 2
