from fastapi import Request

from .providers.codebuddy.api_client import CodeBuddyAPIClient
from .providers.codebuddy.token_manager import CodeBuddyTokenManager
from .usage_stats_manager import UsageStatsManager


def get_token_manager(request: Request) -> CodeBuddyTokenManager:
    return request.app.state.token_manager


def get_api_client(request: Request) -> CodeBuddyAPIClient:
    return request.app.state.api_client


def get_usage_stats(request: Request) -> UsageStatsManager:
    return request.app.state.usage_stats
