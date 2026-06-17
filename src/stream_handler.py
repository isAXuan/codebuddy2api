"""Backward-compatible shim. The canonical home for streaming + aggregation
is now ``src.services.chat_service``.

Imports here re-export the SSE primitives and the legacy
``CodeBuddyStreamService`` wrapper that some callers (anthropic_router,
external scripts) may still reference. Will be removed in step 7 / once
all external callers have migrated.
"""
from typing import Any, Dict

from fastapi.responses import StreamingResponse

from src.services.chat_service import (  # noqa: F401
    SSEConnectionManager,
    StreamResponseAggregator,
    _connection_manager,
    _make_openai_error_json,
    get_codebuddy_api_url,
)


class CodeBuddyStreamService:
    """Thin shim around ChatService streaming/blocking methods. Predates the
    chat_service merge — new code should use ``ChatService`` directly via
    ``Depends(get_chat_service)``.
    """

    def __init__(self):
        # ChatService needs the singletons; this shim is instantiated by
        # callers that have already wired up app.state, so we accept
        # them via __init__ arg or look them up lazily. To preserve the
        # zero-arg constructor used by the old code, we resolve the
        # singletons at call-time using a passed-in app, like the
        # original class did (it pulled from get_http_client() etc.,
        # all of which still work without app.state).
        from src.services.chat_service import ChatService
        self._ChatService = ChatService
        self.connection_manager = SSEConnectionManager(max_retries=3, retry_delay=1.0)

    async def handle_stream_response(
        self, payload: Dict[str, Any], headers: Dict[str, str]
    ) -> StreamingResponse:
        # Mirror the original method by delegating to a transient ChatService
        # instance. The token_manager / api_client / stats aren't used by the
        # streaming path itself (they were already invoked by the caller to
        # produce headers), so we pass None — _handle_streaming touches only
        # the SSE infrastructure.
        svc = self._ChatService(None, None, None)  # type: ignore[arg-type]
        return await svc._handle_streaming(payload, headers)

    async def handle_non_stream_response(
        self, payload: Dict[str, Any], headers: Dict[str, str]
    ) -> Dict[str, Any]:
        svc = self._ChatService(None, None, None)  # type: ignore[arg-type]
        return await svc._handle_blocking(payload, headers)
