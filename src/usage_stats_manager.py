"""
Usage Statistics Manager - Tracks usage stats for models and credentials.
"""
import threading
from collections import defaultdict
from typing import Dict


class UsageStatsManager:
    _instance: "UsageStatsManager | None" = None
    # Use RLock (Re-entrant Lock) to prevent deadlocks when one locked function calls another.
    _lock = threading.RLock()
    model_usage: Dict[str, int]
    credential_usage: Dict[str, int]

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super(UsageStatsManager, cls).__new__(cls)
                    instance.model_usage = defaultdict(int)
                    instance.credential_usage = defaultdict(int)
                    cls._instance = instance
        return cls._instance

    def record_model_usage(self, model_name: str) -> None:
        """Records the usage of a specific model."""
        with self._lock:
            self.model_usage[model_name] += 1

    def record_credential_usage(self, credential_id: str) -> None:
        """Records the usage of a specific credential."""
        with self._lock:
            self.credential_usage[credential_id] += 1

    def get_stats(self) -> Dict[str, Dict[str, int]]:
        """Returns all current usage statistics."""
        with self._lock:
            return {
                "model_usage": dict(self.model_usage),
                "credential_usage": dict(self.credential_usage)
            }
