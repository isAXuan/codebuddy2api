"""
Configuration management for CodeBuddy2API.

Single source of truth: ``config/config.yaml`` (a copy of the checked-in
``config.example.yaml`` is created on first run). Environment variables are
no longer used.

Layers (later overrides earlier):
1. Hard-coded defaults (DEFAULT_CONFIG)
2. config/config.yaml (persisted user overrides, also written by the UI)

The UI Settings API keeps speaking the legacy flat ``CODEBUDDY_*`` keys so
the frontend and existing call sites need no changes; this module translates
between the flat keys and the nested YAML structure internally.
"""
import json
import secrets
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

# --- Paths ---
_CONFIG_YAML_PATH = Path("config/config.yaml")
_CONFIG_EXAMPLE_PATH = Path("config.example.yaml")
_LEGACY_CONFIG_JSON_PATH = Path("config/config.json")

# --- Default nested config (mirrors config.example.yaml) ---
DEFAULT_CONFIG: Dict[str, Any] = {
    "server": {
        "host": "127.0.0.1",
        "port": 8111,
        "password": None,
    },
    "codebuddy": {
        "api_endpoint": "https://www.codebuddy.cn",
        "creds_dir": ".codebuddy_creds",
        "cli_version": "1.0.8",
        "default_user_id": "b5be3a67-237e-4ee6-9b9a-0b9ecd7b454b",
        "models": [
            "cd-sonnet-4.6", "glm-5.1", "glm-5.0", "glm-5.0-turbo", "glm-5v-turbo",
            "glm-4.7", "minimax-m3-pay", "minimax-m2.7", "kimi-k2.6", "hy3-preview",
            "deepseek-v4-pro", "deepseek-v4-flash", "deepseek-v3-2-volc",
        ],
        "credential_rotation_count": 1,
    },
    "http": {
        "ssl_verify": False,
        "request_timeout": 300,
        "connect_timeout": 30,
    },
    "logging": {
        "level": "INFO",
        "rotation": "10 MB",
        "retention": "3 days",
        "compression": "gz",
    },
}

# --- Flat <-> nested key mapping (UI compatibility layer) ---
# Flat keys are the legacy CODEBUDDY_* names used by the Settings API.
_FLAT_KEY_MAP: Dict[str, tuple] = {
    "CODEBUDDY_HOST": ("server", "host"),
    "CODEBUDDY_PORT": ("server", "port"),
    "CODEBUDDY_PASSWORD": ("server", "password"),
    "CODEBUDDY_API_ENDPOINT": ("codebuddy", "api_endpoint"),
    "CODEBUDDY_CREDS_DIR": ("codebuddy", "creds_dir"),
    "CODEBUDDY_CLI_VERSION": ("codebuddy", "cli_version"),
    "CODEBUDDY_DEFAULT_USER_ID": ("codebuddy", "default_user_id"),
    "CODEBUDDY_MODELS": ("codebuddy", "models"),
    "CODEBUDDY_ROTATION_COUNT": ("codebuddy", "credential_rotation_count"),
    "CODEBUDDY_SSL_VERIFY": ("http", "ssl_verify"),
    "CODEBUDDY_REQUEST_TIMEOUT": ("http", "request_timeout"),
    "CODEBUDDY_CONNECT_TIMEOUT": ("http", "connect_timeout"),
    "CODEBUDDY_LOG_LEVEL": ("logging", "level"),
    "CODEBUDDY_LOG_ROTATION": ("logging", "rotation"),
    "CODEBUDDY_LOG_RETENTION": ("logging", "retention"),
    "CODEBUDDY_LOG_COMPRESSION": ("logging", "compression"),
}

# Per-flat-key type for casting values coming from the UI (always strings)
_FLAT_KEY_TYPES: Dict[str, type] = {
    "CODEBUDDY_HOST": str,
    "CODEBUDDY_PORT": int,
    "CODEBUDDY_PASSWORD": type(None),
    "CODEBUDDY_API_ENDPOINT": str,
    "CODEBUDDY_CREDS_DIR": str,
    "CODEBUDDY_CLI_VERSION": str,
    "CODEBUDDY_DEFAULT_USER_ID": str,
    "CODEBUDDY_MODELS": str,  # comma-separated string in flat form
    "CODEBUDDY_ROTATION_COUNT": int,
    "CODEBUDDY_SSL_VERIFY": bool,
    "CODEBUDDY_REQUEST_TIMEOUT": int,
    "CODEBUDDY_CONNECT_TIMEOUT": int,
    "CODEBUDDY_LOG_LEVEL": str,
    "CODEBUDDY_LOG_ROTATION": str,
    "CODEBUDDY_LOG_RETENTION": str,
    "CODEBUDDY_LOG_COMPRESSION": str,
}

# --- Private state ---
_config_cache: Dict[str, Any] = {}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge override into base, returning a new dict.

    Dict values are deep-copied recursively; lists are copied shallowly so
    in-place mutations on the result never leak back into DEFAULT_CONFIG.
    """
    result: Dict[str, Any] = {}
    for k, v in base.items():
        if isinstance(v, dict):
            result[k] = _deep_merge(v, {})
        elif isinstance(v, list):
            result[k] = list(v)
        else:
            result[k] = v
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def _migrate_legacy_json() -> None:
    """One-time migration: config/config.json -> config/config.yaml.

    On failure the legacy json is renamed to config.json.bak so it is
    preserved (not silently lost) and we don't retry forever; a fresh
    default config.yaml is then generated from the example template.
    """
    if not _LEGACY_CONFIG_JSON_PATH.exists() or _CONFIG_YAML_PATH.exists():
        return
    try:
        with open(_LEGACY_CONFIG_JSON_PATH, "r", encoding="utf-8") as f:
            legacy = json.loads(f.read() or "{}")
        nested = _flat_to_nested(legacy)
        merged = _deep_merge(DEFAULT_CONFIG, nested)
        _CONFIG_YAML_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(_CONFIG_YAML_PATH, "w", encoding="utf-8") as f:
            f.write("# Migrated from config/config.json by CodeBuddy2API.\n")
            yaml.safe_dump(merged, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
        _LEGACY_CONFIG_JSON_PATH.unlink()
        print(f"Migrated legacy config.json -> {_CONFIG_YAML_PATH}")
    except Exception as e:  # noqa: BLE001
        # Preserve the unreadable legacy file instead of losing it, and stop
        # retrying on every startup.
        backup = _LEGACY_CONFIG_JSON_PATH.with_suffix(".json.bak")
        try:
            _LEGACY_CONFIG_JSON_PATH.rename(backup)
            print(f"Failed to migrate config.json ({e}); renamed to {backup}. A default config.yaml will be generated.")
        except OSError:
            print(
                f"Failed to migrate config.json ({e}) and could not rename it. "
                "A default config.yaml will be generated."
            )


def _ensure_config_file() -> None:
    """Create config/config.yaml from the example template if missing.

    On first creation a random password is generated so the service is never
    reachable with an empty password. The password is printed to the log and
    noted in the file header; the user can change it later.
    """
    if _CONFIG_YAML_PATH.exists():
        return
    _CONFIG_YAML_PATH.parent.mkdir(parents=True, exist_ok=True)

    generated_password = secrets.token_urlsafe(6)
    header = (
        f"# Auto-generated by CodeBuddy2API on first run.\n"
        f"# A random password was generated: {generated_password}\n"
        f"# Change it by editing server.password below or via the Web UI.\n"
        f"# Template with full comments: config.example.yaml\n"
    )

    if _CONFIG_EXAMPLE_PATH.exists():
        content = _CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8")
        # Replace the template's `password: null` with the generated password,
        # preserving all other comments. Matches the indented key in the server block.
        content = content.replace("  password: null", f"  password: {generated_password}", 1)
        _CONFIG_YAML_PATH.write_text(header + content, encoding="utf-8")
        print(f"Created {_CONFIG_YAML_PATH} from {_CONFIG_EXAMPLE_PATH}.")
    else:
        # Fallback if the template is somehow missing: write defaults with the password set.
        defaults = _deep_merge(DEFAULT_CONFIG, {})
        defaults["server"]["password"] = generated_password
        with open(_CONFIG_YAML_PATH, "w", encoding="utf-8") as f:
            f.write(header)
            yaml.safe_dump(defaults, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
        print(f"Created {_CONFIG_YAML_PATH} with default values.")

    print(f"Generated random password: {generated_password}")
    print("This password is stored in config/config.yaml. Change it as needed.")


def _ensure_password_set() -> None:
    """If server.password is empty, generate a random one and persist it.

    This covers configs created by the deploy script (which copies the
    template verbatim with password: null) or any pre-existing config where
    the password was cleared. Keeps the service from ever running reachable
    with an empty password.
    """
    password = _config_cache.get("server", {}).get("password")
    if password:
        return

    generated = secrets.token_urlsafe(6)
    _config_cache.setdefault("server", {})["password"] = generated
    # Persist back to the YAML file (full overwrite). load_config has already
    # read it, so this only adds the password.
    try:
        _CONFIG_YAML_PATH.parent.mkdir(parents=True, exist_ok=True)
        existing = _CONFIG_YAML_PATH.read_text(encoding="utf-8") if _CONFIG_YAML_PATH.exists() else ""
        if "  password:" in existing:
            # Replace the existing (null/empty) password line, preserving comments.
            import re
            new_content = re.sub(
                r"(^[ \t]+password:[ \t]*).*$",
                rf"\g<1>{generated}",
                existing,
                count=1,
                flags=re.MULTILINE,
            )
            _CONFIG_YAML_PATH.write_text(new_content, encoding="utf-8")
        else:
            save_config_to_yaml()
        print(f"server.password was empty; generated random password: {generated}")
        print("This password is stored in config/config.yaml. Change it as needed.")
    except Exception as e:  # noqa: BLE001
        print(f"Warning: generated a password but failed to persist it: {e}")


def load_config() -> None:
    """Load configuration from YAML into the in-memory cache. Call once at startup."""
    global _config_cache

    _migrate_legacy_json()
    _ensure_config_file()

    # Start from an independent copy so a failed load never mutates DEFAULT_CONFIG.
    config = _deep_merge(DEFAULT_CONFIG, {})
    try:
        with open(_CONFIG_YAML_PATH, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f) or {}
        config = _deep_merge(DEFAULT_CONFIG, loaded)
    except Exception as e:  # noqa: BLE001
        print(f"Error loading {_CONFIG_YAML_PATH}: {e}. Using defaults.")

    _config_cache = config
    _ensure_password_set()
    print("Configuration loaded successfully.")


def _get(section: str, key: str, default: Any = None) -> Any:
    return _config_cache.get(section, {}).get(key, default)


def _set(section: str, key: str, value: Any) -> None:
    _config_cache.setdefault(section, {})[key] = value


# --- Risk acknowledgement (persisted in its own top-level section) ---
_RISK_ACK_KEY = ("service", "risk_acknowledged")


def get_risk_acknowledged() -> bool:
    """Return whether the administrator has acknowledged the usage risk warning."""
    section, key = _RISK_ACK_KEY
    value = _config_cache.get(section, {}).get(key, False)
    if isinstance(value, str):
        return value.lower() in ("true", "1", "t", "y", "yes", "on")
    return bool(value)


def set_risk_acknowledged(value: bool) -> None:
    """Persist the administrator's risk acknowledgement to config.yaml."""
    section, key = _RISK_ACK_KEY
    _config_cache.setdefault(section, {})[key] = bool(value)
    save_config_to_yaml()

# --- Flat <-> nested conversion (for the UI Settings API) ---

def _flat_to_nested(flat: Dict[str, Any]) -> Dict[str, Any]:
    """Convert flat CODEBUDDY_* keys to the nested YAML structure, casting to proper types."""
    nested: Dict[str, Any] = {}
    for flat_key, value in flat.items():
        if flat_key not in _FLAT_KEY_MAP:
            continue
        section, key = _FLAT_KEY_MAP[flat_key]
        expected_type = _FLAT_KEY_TYPES.get(flat_key, str)
        try:
            if flat_key == "CODEBUDDY_MODELS":
                typed = [m.strip() for m in str(value).split(",") if m.strip()] if value else []
            elif flat_key == "CODEBUDDY_PASSWORD":
                typed = value if value not in (None, "") else None
            elif expected_type is bool:
                typed = str(value).lower() in ("true", "1", "t", "y", "yes", "on")
            elif expected_type is int:
                typed = int(value)
            elif expected_type is float:
                typed = float(value)
            else:
                typed = str(value)
        except (ValueError, TypeError):
            typed = value
        nested.setdefault(section, {})[key] = typed
    return nested


def _nested_to_flat(nested: Dict[str, Any]) -> Dict[str, Any]:
    """Convert the nested YAML structure to flat CODEBUDDY_* keys (all strings)."""
    flat: Dict[str, Any] = {}
    for flat_key, (section, key) in _FLAT_KEY_MAP.items():
        value = nested.get(section, {}).get(key)
        if flat_key == "CODEBUDDY_MODELS":
            flat[flat_key] = ",".join(value) if isinstance(value, list) else (str(value) if value is not None else "")
        elif value is None:
            flat[flat_key] = ""
        else:
            # Normalize to string so the flat layer (UI API) has a stable contract:
            # ints/bools become "8111"/"false" rather than leaking native types.
            flat[flat_key] = str(value)
    return flat


def save_config_to_yaml() -> None:
    """Persist the entire in-memory config back to config.yaml (full overwrite)."""
    try:
        _CONFIG_YAML_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(_CONFIG_YAML_PATH, "w", encoding="utf-8") as f:
            f.write("# Auto-generated by CodeBuddy2API. Edit config.example.yaml for commented template.\n")
            yaml.safe_dump(_config_cache, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
    except Exception as e:  # noqa: BLE001
        print(f"Failed to save config to {_CONFIG_YAML_PATH}: {e}")
        raise


# --- Public getters ---

def get_active_config() -> Dict[str, Any]:
    """Return the flat KEY->value dict (for the Settings UI)."""
    return _nested_to_flat(_config_cache)


def get_server_host() -> str:
    return str(_get("server", "host", "127.0.0.1"))


def get_server_port() -> int:
    return int(_get("server", "port", 8111))


def get_server_password() -> Optional[str]:
    return _get("server", "password", None)


def get_codebuddy_api_endpoint() -> str:
    return str(_get("codebuddy", "api_endpoint", "https://www.codebuddy.cn"))


def get_codebuddy_creds_dir() -> str:
    return str(_get("codebuddy", "creds_dir", ".codebuddy_creds"))


def get_log_level() -> str:
    return str(_get("logging", "level", "INFO")).upper()


def get_log_rotation() -> str:
    return str(_get("logging", "rotation", "10 MB"))


def get_log_retention() -> str:
    return str(_get("logging", "retention", "3 days"))


def get_log_compression() -> Optional[str]:
    value = _get("logging", "compression", "gz")
    if value in (None, "", "null", "none"):
        return None
    return str(value)


def get_available_models() -> List[str]:
    models = _get("codebuddy", "models", [])
    if isinstance(models, str):
        return [m.strip() for m in models.split(",") if m.strip()]
    return list(models) if models else []


def get_rotation_count() -> int:
    return int(_get("codebuddy", "credential_rotation_count", 1))


def get_ssl_verify() -> bool:
    value = _get("http", "ssl_verify", False)
    return str(value).lower() == "true" if isinstance(value, str) else bool(value)


def get_cli_version() -> str:
    return str(_get("codebuddy", "cli_version", "1.0.8"))


def get_default_user_id() -> str:
    return str(_get("codebuddy", "default_user_id", ""))


def get_request_timeout() -> float:
    return float(_get("http", "request_timeout", 300))


def get_connect_timeout() -> float:
    return float(_get("http", "connect_timeout", 30))


# --- Public setter for hot-reload (flat keys, UI-facing) ---

# Keys whose change requires rebuilding the loguru handlers.
_LOG_HANDLER_KEYS = {
    "CODEBUDDY_LOG_LEVEL", "CODEBUDDY_LOG_ROTATION",
    "CODEBUDDY_LOG_RETENTION", "CODEBUDDY_LOG_COMPRESSION",
}


def update_settings(new_settings: Dict[str, Any]) -> None:
    """Update live config from flat keys and persist to config.yaml."""
    for flat_key, value in new_settings.items():
        if flat_key not in _FLAT_KEY_MAP:
            continue
        expected_type = _FLAT_KEY_TYPES.get(flat_key, str)
        section, key = _FLAT_KEY_MAP[flat_key]
        try:
            if flat_key == "CODEBUDDY_MODELS":
                typed_value: Any = [m.strip() for m in str(value).split(",") if m.strip()] if value else []
            elif flat_key == "CODEBUDDY_PASSWORD":
                typed_value = value if value not in (None, "") else None
            elif expected_type is bool:
                typed_value = str(value).lower() in ("true", "1", "t", "y", "yes", "on")
            elif expected_type is int:
                typed_value = int(value)
            elif expected_type is float:
                typed_value = float(value)
            else:
                typed_value = str(value)
            _set(section, key, typed_value)
        except (ValueError, TypeError):
            _set(section, key, value)

    save_config_to_yaml()


# --- Initial load ---
# NOTE: config must NOT import logging at module level. logging imports config
# (lazily, inside functions) and self-initializes its handlers on first import,
# which requires config to be fully loaded first. Importing logging here would
# create a circular import that breaks any module that happens to import
# src.core.logging before src.core.config.
load_config()
