"""
CodeBuddy API Router - OpenAI-compatible proxy endpoints
"""
import logging
import time
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from config import get_available_models as _get_available_models

from .auth import authenticate
from .codebuddy_api_client import CodeBuddyAPIClient
from .codebuddy_token_manager import CodeBuddyTokenManager
from .dependencies import get_api_client, get_token_manager, get_usage_stats
from .request_processor import CredentialManager, RequestProcessor
from .stream_handler import CodeBuddyStreamService
from .usage_stats_manager import UsageStatsManager

logger = logging.getLogger(__name__)

router = APIRouter()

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
    """CodeBuddy V1 聊天完成API - 重构后的简洁版本"""
    try:
        # 解析和验证请求体
        try:
            request_body = await request.json()
        except Exception as e:
            logger.error(f"解析请求体失败: {e}")
            raise HTTPException(status_code=400, detail=f"Invalid JSON request body: {str(e)}")

        # 验证请求参数
        RequestProcessor.validate_request(request_body)

        # 获取有效凭证
        credential = await CredentialManager.get_valid_credential(token_manager)

        headers = api_client.generate_codebuddy_headers(
            bearer_token=credential.get('bearer_token'),
            user_id=credential.get('user_id'),
            conversation_id=x_conversation_id,
            conversation_request_id=x_conversation_request_id,
            conversation_message_id=x_conversation_message_id,
            request_id=x_request_id
        )

        # 预处理请求
        payload = RequestProcessor.prepare_payload(request_body)
        usage_stats.record_model_usage(payload.get("model", "unknown"))

        # 使用服务类处理请求
        service = CodeBuddyStreamService()
        client_wants_stream = request_body.get("stream", False)

        if client_wants_stream:
            return await service.handle_stream_response(payload, headers)
        else:
            return await service.handle_non_stream_response(payload, headers)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"CodeBuddy V1 API错误: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@router.get("/v1/models")
async def list_v1_models(_token: str = Depends(authenticate)):
    """获取CodeBuddy V1模型列表"""
    try:
        return {
            "object": "list",
            "data": [{
                "id": model,
                "object": "model",
                "created": int(time.time()),
                "owned_by": "codebuddy"
            } for model in get_available_models_list()]
        }

    except Exception as e:
        logger.error(f"获取V1模型列表错误: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve model list")

@router.get("/v1/credentials", summary="List all available credentials")
async def list_credentials(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    """列出所有可用凭证的详细信息，包括过期状态"""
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
        logger.error(f"获取凭证列表失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/v1/credentials", summary="Add a new credential")
async def add_credential(
    request: Request,
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    """添加一个新的认证凭证"""
    try:
        data = await request.json()
        if not data.get("bearer_token"):
            raise HTTPException(status_code=422, detail="bearer_token is required")

        success = token_manager.add_credential(
            data.get("bearer_token"),
            data.get("user_id"),
            data.get("filename")
        )
        if not success:
            raise HTTPException(status_code=500, detail="Failed to save credential file")

        return {"message": "Credential added successfully"}

    except Exception as e:
        logger.error(f"添加凭证失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/v1/credentials/select", summary="Manually select a credential")
async def select_credential(
    request: Request,
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    """手动选择指定的凭证"""
    try:
        data = await request.json()
        index = data.get("index")
        if index is None:
            raise HTTPException(status_code=422, detail="index is required")

        if not await token_manager.set_manual_credential(index):
            raise HTTPException(status_code=400, detail="Invalid credential index")

        return {"message": f"Credential #{index + 1} selected successfully"}

    except Exception as e:
        logger.error(f"选择凭证失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/v1/credentials/auto", summary="Resume automatic credential rotation")
async def resume_auto_rotation(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    """恢复自动凭证轮换"""
    try:
        await token_manager.clear_manual_selection()
        return {"message": "Resumed automatic credential rotation"}

    except Exception as e:
        logger.error(f"恢复自动轮换失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/v1/credentials/toggle-rotation", summary="Toggle automatic credential rotation")
async def toggle_auto_rotation(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    """切换自动轮换开关"""
    try:
        is_enabled = await token_manager.toggle_auto_rotation()
        status = "enabled" if is_enabled else "disabled"
        message = f"Auto rotation {status}"
        return {
            "message": message,
            "auto_rotation_enabled": is_enabled
        }

    except Exception as e:
        logger.error(f"切换自动轮换失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/v1/credentials/current", summary="Get current credential info")
async def get_current_credential(
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    """获取当前使用的凭证信息"""
    try:
        info = token_manager.get_current_credential_info()
        return info

    except Exception as e:
        logger.error(f"获取当前凭证信息失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/v1/credentials/delete", summary="Delete a credential by index")
async def delete_credential(
    request: Request,
    _token: str = Depends(authenticate),
    token_manager: CodeBuddyTokenManager = Depends(get_token_manager),
):
    """删除一个凭证文件（通过索引）并从列表中移除"""
    try:
        data = await request.json()
        index = data.get("index")
        if index is None or not isinstance(index, int):
            raise HTTPException(status_code=422, detail="Valid integer index is required")

        if not await token_manager.delete_credential_by_index(index):
            raise HTTPException(status_code=400, detail="Invalid index or failed to delete credential")

        return {"message": f"Credential #{index + 1} deleted successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除凭证失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))
