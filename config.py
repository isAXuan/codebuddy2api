"""Backward-compatible shim. Re-exports from src.core.config.

Kept for 1-2 weeks after the structure refactor lands so external scripts
that ``from config import ...`` continue to work. Will be removed once
all known call sites are updated. See
docs/structure-refactor/04-migration-plan.md step 1.5.
"""
from src.core.config import *  # noqa: F401, F403
from src.core.config import _config_cache  # noqa: F401  (used by scripts/run_test_server.py)
