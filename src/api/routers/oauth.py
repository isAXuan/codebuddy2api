"""OAuth2 PKCE HTTP endpoints for the CodeBuddy authentication flow.

Endpoint bodies stay <10 lines — all business logic lives in
``src.services.auth_flow.AuthFlowService`` (see
docs/structure-refactor/03-key-splits.md §2).
"""
from typing import Optional

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse

from src.api.deps import get_auth_flow
from src.core.logging import logger
from src.services.auth_flow import AuthFlowService

router = APIRouter()


@router.get("/auth/start", summary="Start CodeBuddy Authentication")
async def start_device_auth(
    auth_flow: AuthFlowService = Depends(get_auth_flow),
):
    try:
        logger.info("开始启动CodeBuddy认证流程...")
        result = await auth_flow.start()
        if not result.get('success'):
            logger.warning(f"真实认证API失败: {result}")
        else:
            logger.info("真实CodeBuddy认证API启动成功!")
        return result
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
    auth_flow: AuthFlowService = Depends(get_auth_flow),
    device_code: str = Body(None, embed=True),
    code_verifier: str = Body(None, embed=True),
    auth_state: str = Body(None, embed=True),
):
    token_manager = request.app.state.token_manager

    if not auth_state:
        return JSONResponse(content={
            "error": "missing_parameters",
            "error_description": "Missing required parameter: auth_state"
        }, status_code=400)

    logger.info(f"轮询真实CodeBuddy认证状态: {auth_state}")
    poll_result = await auth_flow.poll(auth_state)

    if poll_result.get('status') == 'success':
        token_data = poll_result.get('token_data', {})
        bearer_token = token_data.get('access_token') or token_data.get('bearer_token') if token_data else None
        if bearer_token:
            token_saved = await auth_flow.save_token(token_data, token_manager)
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
        return JSONResponse(content={
            "error": "invalid_token_response",
            "error_description": "No token found in the API response"
        }, status_code=400)

    if poll_result.get('status') == 'pending':
        return JSONResponse(content={
            "error": "authorization_pending",
            "error_description": poll_result.get('message', 'Waiting for user login...'),
            "code": poll_result.get('code')
        }, status_code=400)

    return JSONResponse(content={
        "error": "auth_error",
        "error_description": poll_result.get('message', 'An error occurred during authentication'),
        "details": poll_result
    }, status_code=400)


@router.get("/auth/callback", summary="OAuth2 callback endpoint")
async def oauth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
):
    if error:
        return JSONResponse(
            content={"error": error, "error_description": "Authorization was denied or an error occurred"},
            status_code=400
        )
    return JSONResponse(content={
        "message": "Authorization successful! Please return to the application.",
        "code": code,
        "state": state
    })
