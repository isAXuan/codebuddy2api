from src.stream_handler import StreamResponseAggregator


class TestStreamResponseAggregator:
    def test_content_accumulation(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "id": "chatcmpl-1",
            "model": "test-model",
            "choices": [{"delta": {"content": "Hello"}, "finish_reason": None}]
        })
        agg.process_chunk({
            "id": "chatcmpl-1",
            "model": "test-model",
            "choices": [{"delta": {"content": " world"}, "finish_reason": None}]
        })
        assert agg.data["content"] == "Hello world"
        assert agg.data["id"] == "chatcmpl-1"
        assert agg.data["model"] == "test-model"

    def test_finish_reason(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "id": "chatcmpl-2",
            "choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}]
        })
        assert agg.data["finish_reason"] == "stop"

    def test_usage_extracted(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "id": "chatcmpl-3",
            "choices": [{"delta": {}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        })
        assert agg.data["usage"]["total_tokens"] == 15

    def test_no_choices_skipped(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({"id": "chatcmpl-4"})
        assert agg.data["content"] == ""

    def test_finalize_no_tool_calls(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "id": "chatcmpl-5",
            "model": "test-model",
            "choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}]
        })
        result = agg.finalize()
        assert result["object"] == "chat.completion"
        assert result["choices"][0]["message"]["content"] == "hi"
        assert result["choices"][0]["finish_reason"] == "stop"
        assert result["model"] == "test-model"

    def test_finalize_with_tool_calls(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "id": "chatcmpl-6",
            "model": "test-model",
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "id": "call_abc",
                        "type": "function",
                        "function": {"name": "get_weather", "arguments": '{"city": "NYC"}'}
                    }]
                },
                "finish_reason": None
            }]
        })
        agg.process_chunk({
            "id": "chatcmpl-6",
            "model": "test-model",
            "choices": [{"delta": {}, "finish_reason": "tool_calls"}]
        })
        result = agg.finalize()
        assert result["choices"][0]["finish_reason"] == "tool_calls"
        assert len(result["choices"][0]["message"]["tool_calls"]) == 1
        tc = result["choices"][0]["message"]["tool_calls"][0]
        assert tc["function"]["name"] == "get_weather"

    def test_finalize_generates_id_if_missing(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "choices": [{"delta": {"content": "x"}, "finish_reason": "stop"}]
        })
        result = agg.finalize()
        assert result["id"] is not None
        assert result["model"] == "unknown"

    def test_system_fingerprint(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "id": "chatcmpl-7",
            "system_fingerprint": "fp_abc",
            "choices": [{"delta": {"content": "x"}, "finish_reason": "stop"}]
        })
        result = agg.finalize()
        assert result["system_fingerprint"] == "fp_abc"

    def test_tool_call_incremental_arguments(self):
        agg = StreamResponseAggregator()
        agg.process_chunk({
            "id": "chatcmpl-8",
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "search", "arguments": ""}
                    }]
                },
                "finish_reason": None
            }]
        })
        agg.process_chunk({
            "id": "chatcmpl-8",
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "function": {"arguments": '{"qu'}
                    }]
                },
                "finish_reason": None
            }]
        })
        agg.process_chunk({
            "id": "chatcmpl-8",
            "choices": [{
                "delta": {
                    "tool_calls": [{
                        "function": {"arguments": 'ery": "test"}'}
                    }]
                },
                "finish_reason": "tool_calls"
            }]
        })
        result = agg.finalize()
        tc = result["choices"][0]["message"]["tool_calls"][0]
        assert tc["function"]["arguments"] == '{"query": "test"}'
