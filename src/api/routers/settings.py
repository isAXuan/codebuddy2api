"""
Settings Router - For loading and saving config/config.yaml settings.
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from src.api.deps import authenticate, get_usage_stats
from src.core.config import (
    _LOG_HANDLER_KEYS,
    get_active_config,
    get_log_level,
    get_risk_acknowledged,
    set_risk_acknowledged,
    update_settings,
)
from src.core.http_client import rebuild_http_client
from src.core.logging import apply_log_level, logger

router = APIRouter()

SETTING_LABELS = {
    "CODEBUDDY_HOST": "服务主机地址",
    "CODEBUDDY_PORT": "服务端口",
    "CODEBUDDY_PASSWORD": "API 服务访问密码",
    "CODEBUDDY_API_ENDPOINT": "CodeBuddy 官方API端点",
    "CODEBUDDY_CREDS_DIR": "凭证文件目录",
    "CODEBUDDY_LOG_LEVEL": "日志级别 (DEBUG/INFO/WARNING/ERROR/CRITICAL)",
    "CODEBUDDY_LOG_ROTATION": "日志轮转大小 (如 10 MB)",
    "CODEBUDDY_LOG_RETENTION": "日志保留时长 (如 3 days / 1 week / 10)",
    "CODEBUDDY_LOG_COMPRESSION": "日志压缩格式 (gz/zip/bz2/xz,留空不压缩)",
    "CODEBUDDY_MODELS": "可用模型列表 (逗号分隔)",
    "CODEBUDDY_ROTATION_COUNT": "凭证轮换频率 (N次请求/凭证，设为0关闭轮换)",
    "CODEBUDDY_SSL_VERIFY": "SSL验证 (true/false，默认关闭)",
    "CODEBUDDY_CLI_VERSION": "CLI 版本号 (User-Agent 等头部使用)",
    "CODEBUDDY_DEFAULT_USER_ID": "默认 User-ID (请求头中使用)",
    "CODEBUDDY_REQUEST_TIMEOUT": "请求超时时间 (秒)",
    "CODEBUDDY_CONNECT_TIMEOUT": "连接超时时间 (秒)",
}

_HTTP_CLIENT_REBUILD_KEYS = {"CODEBUDDY_SSL_VERIFY", "CODEBUDDY_REQUEST_TIMEOUT", "CODEBUDDY_CONNECT_TIMEOUT"}

class Settings(BaseModel):
    settings: Dict[str, Any]


class RiskAckRequest(BaseModel):
    acknowledged: bool = True


class RiskAckResponse(BaseModel):
    acknowledged: bool


@router.get("/settings", summary="Get all current active settings and labels")
async def get_settings(_token: str = Depends(authenticate)):
    """Returns the current config and their labels."""
    try:
        return {
            "settings": get_active_config(),
            "labels": SETTING_LABELS
        }
    except Exception as e:
        logger.error(f"Error retrieving active config: {e}")
        raise HTTPException(status_code=500, detail="Could not retrieve settings.")

@router.post("/settings", summary="Save and hot-reload settings")
async def save_settings(new_settings: Settings, _token: str = Depends(authenticate)):
    """Saves settings to config.yaml and hot-reloads them into memory."""
    try:
        changed_keys = set(new_settings.settings.keys())
        update_settings(new_settings.settings)

        if changed_keys & _HTTP_CLIENT_REBUILD_KEYS:
            await rebuild_http_client()

        if changed_keys & _LOG_HANDLER_KEYS:
            apply_log_level(get_log_level())

        return {"message": "Settings saved and hot-reloaded successfully!"}
    except Exception as e:
        logger.error(f"Error saving settings: {e}")
        raise HTTPException(status_code=500, detail="Failed to save settings file.")

@router.get("/stats", summary="Get usage statistics")
async def get_usage_stats_endpoint(
    _token: str = Depends(authenticate),
    usage_stats=Depends(get_usage_stats),
):
    """Returns usage statistics for models and credentials."""
    try:
        return usage_stats.get_stats()
    except Exception as e:
        logger.error(f"Error retrieving usage stats: {e}")
        raise HTTPException(status_code=500, detail="Could not retrieve usage statistics.")


@router.get("/risk-acknowledged", summary="Check whether the risk warning has been acknowledged")
async def get_risk_acknowledged_endpoint(_token: str = Depends(authenticate)):
    """Returns the current risk acknowledgement status persisted in config.yaml."""
    try:
        return RiskAckResponse(acknowledged=get_risk_acknowledged())
    except Exception as e:
        logger.error(f"Error retrieving risk acknowledgement status: {e}")
        raise HTTPException(status_code=500, detail="Could not retrieve risk acknowledgement status.")


@router.post("/risk-acknowledged", summary="Acknowledge the risk warning")
async def acknowledge_risk_endpoint(request: RiskAckRequest, _token: str = Depends(authenticate)):
    """Persists the administrator's acknowledgement of the usage risk warning."""
    try:
        set_risk_acknowledged(request.acknowledged)
        return RiskAckResponse(acknowledged=get_risk_acknowledged())
    except Exception as e:
        logger.error(f"Error saving risk acknowledgement: {e}")
        raise HTTPException(status_code=500, detail="Failed to save risk acknowledgement.")
