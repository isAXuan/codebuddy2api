"""Backward-compatible shim. Re-exports from src.api.routers.codebuddy_openai.

Kept for 1-2 weeks after the structure refactor lands. See
docs/structure-refactor/04-migration-plan.md "Shim 兼容层".
"""
from src.api.routers.codebuddy_openai import router  # noqa: F401
