"""Backward-compatible shim. Re-exports the OAuth2 router from
src.api.routers.oauth. The business logic now lives in
``src.services.auth_flow.AuthFlowService``.

Kept for 1-2 weeks. See docs/structure-refactor/04-migration-plan.md
"Shim 兼容层".
"""
from src.api.routers.oauth import router  # noqa: F401
