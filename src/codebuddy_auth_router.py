"""
CodeBuddy Authentication Router - OAuth2 PKCE flow
"""
import base64
import hashlib
import json
import secrets
import time
import uuid
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from src.core.config import get_cli_version, get_codebuddy_api_endpoint, get_server_password

from .core.logging import logger


def _get_host() -> str:
    endpoint = get_codebuddy_api_endpoint()
    return urlparse(endpoint).hostname or endpoint


def _get_auth_token_endpoint() -> str:
    return f"{get_codebuddy_api_endpoint()}/v2/plugin/auth/token"


def _get_auth_state_endpoint() -> str:
    return f"{get_codebuddy_api_endpoint()}/v2/plugin/auth/state"


_last_auth_state: Optional[str] = None

router = APIRouter()


def get_jwt_secret() -> str:
    password = get_server_password()
    if not password:
        raise RuntimeError("CODEBUDDY_PASSWORD is not configured; cannot generate JWT secret")
    return hashlib.sha256(password.encode()).hexdigest()


ALGORITHM = "HS256"

# --- Helper Functions ---
def generate_auth_state() -> str:
    """生成CodeBuddy认证的state参数"""
    timestamp = int(time.time())
    random_part = secrets.token_hex(16)
    return f"{random_part}_{timestamp}"

def get_auth_start_headers() -> Dict[str, str]:
    request_id = str(uuid.uuid4()).replace('-', '')
    host = _get_host()
    version = get_cli_version()
    return {
        'Host': host,
        'Accept': 'application/json, text/plain, */*',
        'Content-Type': 'application/json',
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
        'Connection': 'close',
        'X-Requested-With': 'XMLHttpRequest',
        'X-Domain': host,
        'X-No-Authorization': 'true',
        'X-No-User-Id': 'true',
        'X-No-Enterprise-Id': 'true',
        'X-No-Department-Info': 'true',
        'User-Agent': f'CLI/{version} CodeBuddy/{version}',
        'X-Product': 'SaaS',
        'X-Request-ID': request_id,
    }

def get_auth_poll_headers() -> Dict[str, str]:
    request_id = str(uuid.uuid4()).replace('-', '')
    span_id = secrets.token_hex(8)
    host = _get_host()
    version = get_cli_version()
    return {
        'Host': host,
        'Accept': 'application/json, text/plain, */*',
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
        'Connection': 'close',
        'X-Requested-With': 'XMLHttpRequest',
        'X-Request-ID': request_id,
        'b3': f'{request_id}-{span_id}-1-',
        'X-B3-TraceId': request_id,
        'X-B3-ParentSpanId': '',
        'X-B3-SpanId': span_id,
        'X-B3-Sampled': '1',
        'X-No-Authorization': 'true',
        'X-No-User-Id': 'true',
        'X-No-Enterprise-Id': 'true',
        'X-No-Department-Info': 'true',
        'X-Domain': host,
        'User-Agent': f'CLI/{version} CodeBuddy/{version}',
        'X-Product': 'SaaS',
    }

async def start_codebuddy_auth() -> Dict[str, Any]:
    """启动CodeBuddy认证流程"""
    try:
        logger.info("启动CodeBuddy认证流程...")

        headers = get_auth_start_headers()

        # 调用 /v2/plugin/auth/state 获取认证状态和URL
        async with httpx.AsyncClient(verify=False) as client:
            # 为避免上游/中间层缓存，添加随机nonce参数，确保每次请求唯一
            nonce = secrets.token_hex(8)
            state_url = f"{_get_auth_state_endpoint()}?platform=CLI&nonce={nonce}"
            payload = {"nonce": nonce}

            response = await client.post(state_url, json=payload, headers=headers, timeout=30)

            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0 and result.get('data'):
                    data = result['data']
                    auth_state = data.get('state')
                    auth_url = data.get('authUrl')

                    if auth_state and auth_url:
                        global _last_auth_state
                        if _last_auth_state and auth_state == _last_auth_state:
                            logger.warning("上游返回的state与上一次相同，尝试重新获取新的state...")
                            try:
                                nonce2 = secrets.token_hex(8)
                                state_url2 = f"{_get_auth_state_endpoint()}?platform=CLI&nonce={nonce2}"
                                payload2 = {"nonce": nonce2}
                                async with httpx.AsyncClient(verify=False) as client2:
                                    response2 = await client2.post(
                            state_url2, json=payload2,
                            headers=headers, timeout=30
                        )
                                if response2.status_code == 200:
                                    result2 = response2.json()
                                    if result2.get('code') == 0 and result2.get('data'):
                                        data2 = result2['data']
                                        ns = data2.get('state')
                                        nu = data2.get('authUrl')
                                        if ns and nu and ns != auth_state:
                                            auth_state = ns
                                            auth_url = nu
                            except Exception:
                                pass
                        token_endpoint = f"{_get_auth_token_endpoint()}?state={auth_state}"
                        _last_auth_state = auth_state

                        return {
                            "success": True,
                            "method": "codebuddy_real_auth",
                            "auth_state": auth_state,
                            "verification_uri_complete": auth_url,
                            "verification_uri": get_codebuddy_api_endpoint(),
                            "token_endpoint": token_endpoint,
                            "expires_in": 1800,
                            "interval": 5,
                            "status": "awaiting_login",
"instructions": "Please click the link to complete CodeBuddy login",
                             "message": "Please use the provided link to log in to CodeBuddy",
                            "platform": "CLI"
                        }

        return {
            "success": False,
            "error": "auth_start_failed",
            "message": "Failed to start authentication flow"
        }

    except Exception as e:
        logger.error(f"启动CodeBuddy认证失败: {e}")
        return {
            "success": False,
            "error": "auth_start_failed",
            "message": f"Authentication start failed: {str(e)}"
        }

async def poll_codebuddy_auth_status(auth_state: str) -> Dict[str, Any]:
    """轮询CodeBuddy认证状态"""
    try:
        headers = get_auth_poll_headers()
        url = f"{_get_auth_token_endpoint()}?state={auth_state}"

        async with httpx.AsyncClient(verify=False) as client:
            response = await client.get(url, headers=headers, timeout=30)

            if response.status_code == 200:
                result = response.json()

                if result.get('code') == 11217:
                    # 仍在等待登录
                    return {
                        "status": "pending",
                        "message": result.get('msg', 'login ing...'),
                        "code": result.get('code')
                    }
                elif result.get('code') == 0 and result.get('data') and result.get('data', {}).get('accessToken'):
                    # 认证成功，获得token
                    data = result.get('data', {})
                    return {
                        "status": "success",
                        "message": "Authentication successful!",
                        "token_data": {
                            "access_token": data.get('accessToken'),
                            "bearer_token": data.get('accessToken'),
                            "token_type": data.get('tokenType', 'Bearer'),
                            "expires_in": data.get('expiresIn'),
                            "refresh_token": data.get('refreshToken'),
                            "session_state": data.get('sessionState'),
                            "scope": data.get('scope'),
                            "domain": data.get('domain'),
                            "full_response": result
                        }
                    }
                else:
                    # 其他状态码
                    return {
                        "status": "unknown",
                        "message": result.get('msg', 'Unknown status'),
                        "code": result.get('code'),
                        "response": result
                    }
            else:
                return {
                    "status": "error",
                    "message": f"API request failed, status code: {response.status_code}",
                    "response_text": response.text
                }

    except Exception as e:
        logger.error(f"轮询认证状态失败: {e}")
        return {
            "status": "error",
            "message": f"Polling failed: {str(e)}"
        }

async def save_codebuddy_token(token_data: Dict[str, Any], token_manager) -> bool:
    """Save CodeBuddy token to file"""
    try:
        token_data["created_at"] = int(time.time())

        # 从JWT中解析用户信息
        bearer_token = token_data.get("access_token") or token_data.get("bearer_token")
        user_id = "unknown"
        user_info = {}

        try:
            if bearer_token and '.' in bearer_token:
                # 分割JWT token
                parts = bearer_token.split('.')
                if len(parts) >= 2:
                    payload_part = parts[1]

                    # 修复Base64 padding问题
                    missing_padding = len(payload_part) % 4
                    if missing_padding:
                        payload_part += '=' * (4 - missing_padding)

                    # 解码JWT payload
                    try:
                        payload = base64.urlsafe_b64decode(payload_part)
                        jwt_data = json.loads(payload.decode('utf-8'))

                        # 提取用户信息，优先使用邮箱作为用户标识
                        user_id = (jwt_data.get('email') or
                                 jwt_data.get('preferred_username') or
                                 jwt_data.get('sub') or
                                 "unknown")

                        # 保存完整的用户信息
                        user_info = {
                            'sub': jwt_data.get('sub'),
                            'email': jwt_data.get('email'),
                            'preferred_username': jwt_data.get('preferred_username'),
                            'name': jwt_data.get('name'),
                            'given_name': jwt_data.get('given_name'),
                            'family_name': jwt_data.get('family_name'),
                            'exp': jwt_data.get('exp'),
                            'iat': jwt_data.get('iat'),
                            'scope': jwt_data.get('scope'),
                            'session_state': jwt_data.get('sid')
                        }

                        # 移除None值
                        user_info = {k: v for k, v in user_info.items() if v is not None}

                        logger.info(f"成功解析JWT，用户: {user_id}")
                        logger.debug(f"JWT用户信息: {user_info}")

                    except (json.JSONDecodeError, UnicodeDecodeError) as decode_error:
                        logger.warning(f"JWT payload解码失败: {decode_error}")
                        user_id = token_data.get('domain', 'unknown')
                else:
                    logger.warning("JWT格式无效：缺少必要的部分")
                    user_id = token_data.get('domain', 'unknown')
            else:
                logger.warning("Bearer token为空或格式无效")
                user_id = token_data.get('domain', 'unknown')

        except Exception as e:
            logger.error(f"JWT解析过程发生异常: {e}")
            user_id = token_data.get('domain', 'unknown')

        # 构建完整的凭证数据
        credential_data = {
            "bearer_token": bearer_token,
            "user_id": user_id,
            "created_at": int(time.time()),
            "expires_in": token_data.get('expires_in'),
            "refresh_token": token_data.get('refresh_token'),
            "token_type": token_data.get('token_type', 'Bearer'),
            "scope": token_data.get('scope'),
            "domain": token_data.get('domain'),
            "session_state": token_data.get('session_state'),
            "user_info": user_info,
            "full_response": token_data  # 保存完整的原始响应
        }

        # 移除None值，保持文件整洁
        credential_data = {k: v for k, v in credential_data.items() if v is not None}

        # 生成更友好的文件名
        timestamp = int(time.time())
        safe_user_id = "".join(c for c in user_id if c.isalnum() or c in "._-")[:20]
        filename = f"codebuddy_{safe_user_id}_{timestamp}.json"

        # 使用token管理器保存
        success = token_manager.add_credential_with_data(
            credential_data=credential_data,
            filename=filename
        )

        if success:
            logger.info(f"成功保存CodeBuddy token，用户: {user_id}，文件: {filename}")

        return success

    except Exception as e:
        logger.error(f"保存CodeBuddy token失败: {e}")
        return False

# --- API Endpoints ---
@router.get("/auth/start", summary="Start CodeBuddy Authentication")
async def start_device_auth():
    """启动CodeBuddy认证流程"""
    try:
        logger.info("开始启动CodeBuddy认证流程...")

        # 尝试真实的CodeBuddy认证API
        real_auth_result = await start_codebuddy_auth()

        if real_auth_result.get('success'):
            logger.info("真实CodeBuddy认证API启动成功!")
            return real_auth_result
        else:
            logger.warning(f"真实认证API失败: {real_auth_result}")
            return real_auth_result

    except Exception as e:
        logger.error(f"认证启动过程发生异常: {e}")
        return {
            "success": False,
            "error": "Unexpected error",
            "message": f"Authentication start failed: {str(e)}"
        }

@router.post("/auth/poll", summary="Poll for OAuth token")
async def poll_for_token(
    request: Request,
    device_code: str = Body(None, embed=True),
    code_verifier: str = Body(None, embed=True),
    auth_state: str = Body(None, embed=True)
):
    """Poll CodeBuddy token endpoint"""
    token_manager = request.app.state.token_manager

    # 如果有auth_state，说明是真实的CodeBuddy认证流程
    if auth_state:
        logger.info(f"轮询真实CodeBuddy认证状态: {auth_state}")
        poll_result = await poll_codebuddy_auth_status(auth_state)

        if poll_result.get('status') == 'success':
            # 认证成功，保存token
            token_data = poll_result.get('token_data', {})
            if token_data:
                # 提取token信息
                bearer_token = token_data.get('access_token') or token_data.get('bearer_token')
                if bearer_token:
                    # 保存token
                    token_saved = await save_codebuddy_token(token_data, token_manager)
                    return JSONResponse(content={
                        "access_token": bearer_token,
                        "token_type": token_data.get('token_type', 'Bearer'),
                        "expires_in": token_data.get('expires_in'),
                        "refresh_token": token_data.get('refresh_token'),
                        "scope": token_data.get('scope'),
                        "saved": token_saved,
                        "message": "Authentication successful! 🎉",
                        "user_info": token_data,
                        "domain": token_data.get('domain')
                    }, status_code=200)
                else:
                    return JSONResponse(content={
                        "error": "invalid_token_response",
                        "error_description": "No token found in the API response"
                    }, status_code=400)
        elif poll_result.get('status') == 'pending':
            # 仍在等待
            return JSONResponse(content={
                "error": "authorization_pending",
                "error_description": poll_result.get('message', 'Waiting for user login...'),
                "code": poll_result.get('code')
            }, status_code=400)
        else:
            # 错误状态
            return JSONResponse(content={
                "error": "auth_error",
                "error_description": poll_result.get('message', 'An error occurred during authentication'),
                "details": poll_result
            }, status_code=400)
    else:
        return JSONResponse(content={
            "error": "missing_parameters",
            "error_description": "Missing required parameter: auth_state"
        }, status_code=400)

@router.get("/auth/callback", summary="OAuth2 callback endpoint")
async def oauth_callback(code: Optional[str] = None, state: Optional[str] = None, error: Optional[str] = None):
    """OAuth2回调端点"""
    if error:
        return JSONResponse(
            content={"error": error, "error_description": "Authorization was denied or an error occurred"},
            status_code=400
        )

    return JSONResponse(
        content={
            "message": "Authorization successful! Please return to the application.",
            "code": code,
            "state": state
        }
    )
