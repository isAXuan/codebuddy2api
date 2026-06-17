"""CodeBuddy OAuth2 PKCE flow business logic.

Extracted from the previous src/codebuddy_auth_router.py (see
docs/structure-refactor/03-key-splits.md §2).

AuthFlowService is **stateful** — it holds ``_last_auth_state`` to detect
when the upstream returns the same state as the previous call. To preserve
that across requests it MUST be instantiated as a singleton and stored on
``app.state.auth_flow``; injected via ``get_auth_flow`` in api/deps.py.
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

from src.core.config import get_cli_version, get_codebuddy_api_endpoint
from src.core.logging import logger


class AuthFlowService:
    """Stateful orchestrator for the CodeBuddy OAuth2 PKCE flow.

    Singleton lifecycle (see docs/structure-refactor/03-key-splits.md §2.2):
    - Created once in web.lifespan and stored on ``app.state.auth_flow``.
    - Injected into the oauth router via ``get_auth_flow`` (api/deps.py).
    - ``_last_auth_state`` is per-instance state — kept across HTTP requests
      so that consecutive ``start()`` calls can detect a stale upstream
      ``state`` and re-issue the request to obtain a fresh one.
    """

    def __init__(self) -> None:
        self._last_auth_state: Optional[str] = None

    # ------------------------------------------------------------------
    # endpoint helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _host() -> str:
        endpoint = get_codebuddy_api_endpoint()
        return urlparse(endpoint).hostname or endpoint

    @staticmethod
    def _token_endpoint() -> str:
        return f"{get_codebuddy_api_endpoint()}/v2/plugin/auth/token"

    @staticmethod
    def _state_endpoint() -> str:
        return f"{get_codebuddy_api_endpoint()}/v2/plugin/auth/state"

    # ------------------------------------------------------------------
    # header builders
    # ------------------------------------------------------------------

    def _start_headers(self) -> Dict[str, str]:
        request_id = str(uuid.uuid4()).replace('-', '')
        host = self._host()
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

    def _poll_headers(self) -> Dict[str, str]:
        request_id = str(uuid.uuid4()).replace('-', '')
        span_id = secrets.token_hex(8)
        host = self._host()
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

    # ------------------------------------------------------------------
    # operations
    # ------------------------------------------------------------------

    async def start(self) -> Dict[str, Any]:
        """Kick off the CodeBuddy auth flow and return device-code-style payload."""
        try:
            logger.info("启动CodeBuddy认证流程...")

            headers = self._start_headers()

            async with httpx.AsyncClient(verify=False) as client:
                # nonce avoids upstream/intermediate caching of the state response
                nonce = secrets.token_hex(8)
                state_url = f"{self._state_endpoint()}?platform=CLI&nonce={nonce}"
                payload = {"nonce": nonce}

                response = await client.post(state_url, json=payload, headers=headers, timeout=30)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('code') == 0 and result.get('data'):
                        data = result['data']
                        auth_state = data.get('state')
                        auth_url = data.get('authUrl')

                        if auth_state and auth_url:
                            if self._last_auth_state and auth_state == self._last_auth_state:
                                logger.warning("上游返回的state与上一次相同，尝试重新获取新的state...")
                                try:
                                    nonce2 = secrets.token_hex(8)
                                    state_url2 = f"{self._state_endpoint()}?platform=CLI&nonce={nonce2}"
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
                            token_endpoint = f"{self._token_endpoint()}?state={auth_state}"
                            self._last_auth_state = auth_state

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

    async def poll(self, auth_state: str) -> Dict[str, Any]:
        """Poll the CodeBuddy auth state until the user completes the login."""
        try:
            headers = self._poll_headers()
            url = f"{self._token_endpoint()}?state={auth_state}"

            async with httpx.AsyncClient(verify=False) as client:
                response = await client.get(url, headers=headers, timeout=30)

                if response.status_code == 200:
                    result = response.json()

                    if result.get('code') == 11217:
                        return {
                            "status": "pending",
                            "message": result.get('msg', 'login ing...'),
                            "code": result.get('code')
                        }
                    if result.get('code') == 0 and result.get('data') and result.get('data', {}).get('accessToken'):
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
                    return {
                        "status": "unknown",
                        "message": result.get('msg', 'Unknown status'),
                        "code": result.get('code'),
                        "response": result
                    }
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

    async def save_token(self, token_data: Dict[str, Any], token_manager) -> bool:
        """Persist a token returned by ``poll`` into the credential store."""
        try:
            token_data["created_at"] = int(time.time())

            bearer_token = token_data.get("access_token") or token_data.get("bearer_token")
            user_id = "unknown"
            user_info: Dict[str, Any] = {}

            try:
                if bearer_token and '.' in bearer_token:
                    parts = bearer_token.split('.')
                    if len(parts) >= 2:
                        payload_part = parts[1]

                        # Fix Base64 padding
                        missing_padding = len(payload_part) % 4
                        if missing_padding:
                            payload_part += '=' * (4 - missing_padding)

                        try:
                            payload = base64.urlsafe_b64decode(payload_part)
                            jwt_data = json.loads(payload.decode('utf-8'))

                            user_id = (jwt_data.get('email') or
                                     jwt_data.get('preferred_username') or
                                     jwt_data.get('sub') or
                                     "unknown")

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
                "full_response": token_data
            }

            credential_data = {k: v for k, v in credential_data.items() if v is not None}

            timestamp = int(time.time())
            safe_user_id = "".join(c for c in user_id if c.isalnum() or c in "._-")[:20]
            filename = f"codebuddy_{safe_user_id}_{timestamp}.json"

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


# ---------------------------------------------------------------------------
# JWT secret derived from the configured server password.
# Kept here (rather than api/deps.py) so api/deps stays free of project-specific
# crypto helpers; only the OAuth2 router consumes it today.
# ---------------------------------------------------------------------------

ALGORITHM = "HS256"


def get_jwt_secret() -> str:
    from src.core.config import get_server_password
    password = get_server_password()
    if not password:
        raise RuntimeError("CODEBUDDY_PASSWORD is not configured; cannot generate JWT secret")
    return hashlib.sha256(password.encode()).hexdigest()
