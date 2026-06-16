"""
CodeBuddy API Router - OpenAI-compatible proxy endpoints
"""
import time
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from config import get_available_models as _get_available_models

from .auth import authenticate
from .codebuddy_api_client import CodeBuddyAPIClient
from .codebuddy_token_manager import CodeBuddyTokenManager
from .dependencies import get_api_client, get_token_manager, get_usage_stats
from .logger import log_request, log_response, logger
from .models import (
    ModelInfo,
    ModelListResponse,
    OpenAIError,
    OpenAIErrorResponse,
)
from .request_processor import CredentialManager, RequestProcessor
from .stream_handler import CodeBuddyStreamService
from .usage_stats_manager import UsageStatsManager

router = APIRouter()


def _error_response(status_code: int, message: str, error_type: str = "server_error", code: str = None) -> JSONResponse:
    body = OpenAIErrorResponse(error=OpenAIError(message=message, type=error_type, code=code))
    return JSONResponse(status_code=status_code, content=body.model_dump(exclude_none=True))


def get_available_models_list() -> List[str]:
    return _get_available_models()


# --- API Endpoints ---

@router.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    x_conversation_id: Optional[str] = Header(None, alias="X-Conversation-ID"),
    x_conversation_request_id: Optional[str] = Header(None, alias="X-Conversation-Request-ID"),
    x_conversation_message_id: Optional[str] = Header(None, alias="X-Conversation-Message-ID"),
    x_request_id: Optional[str] = Header(None, alias="X-Request-ID"),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
    api_client: CodeBuddyAPIClient = Depends(get_api_client),
    usage_stats: UsageStatsManager = Depends(get_usage_stats),
    _token: str = Depends(authenticate)
):
    try:
        try:
            raw_body = await request.json()
        except Exception as e:
            return _error_response(400, f"Invalid JSON request body: {str(e)}", "invalid_request_error")

        chat_request = RequestProcessor.parse_and_validate_request(raw_body)

        credential = await CredentialManager.get_valid_credential(token_manager)

        headers = api_client.generate_codebuddy_headers(
            bearer_token=credential.get('bearer_token'),
            user_id=credential.get('user_id'),
            conversation_id=x_conversation_id,
            conversation_request_id=x_conversation_request_id,
            conversation_message_id=x_conversation_message_id,
            request_id=x_request_id
        )

        payload = RequestProcessor.prepare_payload(chat_request)
        usage_stats.record_model_usage(payload.get("model", "unknown"))

        log_request("openai", payload, payload.get("model", "unknown"), chat_request.stream)

        service = CodeBuddyStreamService()

        if chat_request.stream:
            log_response("openai", payload.get("model", "unknown"), True, "stream_started")
            return await service.handle_stream_response(payload, headers)
        else:
            result = await service.handle_non_stream_response(payload, headers)
            content = ""
            choices = result.get("choices", [])
            if choices:
                content = choices[0].get("message", {}).get("content", "") or ""
            log_response("openai", payload.get("model", "unknown"), False, "ok", content_preview=content)
            return result

    except HTTPException as e:
        log_response("openai", "unknown", False, "error", error=str(e.detail))
        return _error_response(e.status_code, str(e.detail), "server_error")
    except Exception as e:
        logger.error(f"Chat completions error: {e}")
        log_response("openai", "unknown", False, "error", error=str(e))
        return _error_response(500, f"Internal server error: {str(e)}", "server_error")


@router.get("/v1/models")
async def list_v1_models(_token: str = Depends(authenticate)):
    try:
        models = get_available_models_list()
        return ModelListResponse(
            data=[ModelInfo(id=m, created=int(time.time())) for m in models]
        )
    except Exception as e:
        logger.error(f"Failed to list models: {e}")
        return _error_response(500, "Failed to retrieve model list", "server_error")


@router.get("/v1/credentials", summary="List all available credentials")
async def list_credentials(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    try:
        credentials_info = token_manager.get_credentials_info()
        safe_credentials = []

        for info in credentials_info:
            if info['time_remaining'] is not None and info['time_remaining'] > 0:
                days, remainder = divmod(info['time_remaining'], 86400)
                hours, remainder = divmod(remainder, 3600)
                minutes = remainder // 60
                if days > 0:
                    time_remaining_str = f"{days}d {hours}h"
                elif hours > 0:
                    time_remaining_str = f"{hours}h {minutes}m"
                else:
                    time_remaining_str = f"{minutes}m"
            else:
                time_remaining_str = (
                    "Expired" if info['time_remaining'] is not None else "Unknown"
                )

            safe_credentials.append({
                **info,
                "time_remaining_str": time_remaining_str,
                "has_token": info.get('has_token', False),
            })

        return {"credentials": safe_credentials}

    except Exception as e:
        logger.error(f"Failed to list credentials: {e}")
        return _error_response(500, str(e), "server_error")


@router.post("/v1/credentials", summary="Add a new credential")
async def add_credential(
    request: Request,
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    try:
        data = await request.json()
        if not data.get("bearer_token"):
            return _error_response(422, "bearer_token is required", "invalid_request_error")

        success = token_manager.add_credential(
            data.get("bearer_token"),
            data.get("user_id"),
            data.get("filename")
        )
        if not success:
            return _error_response(500, "Failed to save credential file", "server_error")

        return {"message": "Credential added successfully"}

    except Exception as e:
        logger.error(f"Failed to add credential: {e}")
        return _error_response(500, str(e), "server_error")


@router.post("/v1/credentials/select", summary="Manually select a credential")
async def select_credential(
    request: Request,
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    try:
        data = await request.json()
        index = data.get("index")
        if index is None:
            return _error_response(422, "index is required", "invalid_request_error")

        if not await token_manager.set_manual_credential(index):
            return _error_response(400, "Invalid credential index", "invalid_request_error")

        return {"message": f"Credential #{index + 1} selected successfully"}

    except Exception as e:
        logger.error(f"Failed to select credential: {e}")
        return _error_response(500, str(e), "server_error")


@router.post("/v1/credentials/auto", summary="Resume automatic credential rotation")
async def resume_auto_rotation(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    try:
        await token_manager.clear_manual_selection()
        return {"message": "Resumed automatic credential rotation"}

    except Exception as e:
        logger.error(f"Failed to resume auto rotation: {e}")
        return _error_response(500, str(e), "server_error")


@router.post("/v1/credentials/toggle-rotation", summary="Toggle automatic credential rotation")
async def toggle_auto_rotation(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    try:
        is_enabled = await token_manager.toggle_auto_rotation()
        status = "enabled" if is_enabled else "disabled"
        return {
            "message": f"Auto rotation {status}",
            "auto_rotation_enabled": is_enabled
        }

    except Exception as e:
        logger.error(f"Failed to toggle auto rotation: {e}")
        return _error_response(500, str(e), "server_error")


@router.get("/v1/credentials/current", summary="Get current credential info")
async def get_current_credential(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    try:
        info = token_manager.get_current_credential_info()
        return info

    except Exception as e:
        logger.error(f"Failed to get current credential: {e}")
        return _error_response(500, str(e), "server_error")


@router.post("/v1/credentials/delete", summary="Delete a credential by index")
async def delete_credential(
    request: Request,
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    try:
        data = await request.json()
        index = data.get("index")
        if index is None or not isinstance(index, int):
            return _error_response(422, "Valid integer index is required", "invalid_request_error")

        if not await token_manager.delete_credential_by_index(index):
            return _error_response(400, "Invalid index or failed to delete credential", "invalid_request_error")

        return {"message": f"Credential #{index + 1} deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete credential: {e}")
        return _error_response(500, str(e), "server_error")
