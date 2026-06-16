"""
Configuration management for CodeBuddy2API

Implements a multi-layered configuration system with hot-reloading.
Priority order:
1. In-memory config (for hot-settings from the UI)
2. config.json file (for persisted user overrides)
3. Environment variables (for deployment, e.g., Docker)
4. Hard-coded defaults
"""
import json
import os
from typing import Any, Callable, Dict, Optional, cast

from src.core.logging import logger

# --- Private State ---
_config_cache: Dict[str, Any] = {}
_CONFIG_JSON_PATH = 'config/config.json'  # Use a path inside a directory

_DEFAULT_CONFIG = {
    "CODEBUDDY_HOST": "127.0.0.1",
    "CODEBUDDY_PORT": 8111,
    "CODEBUDDY_PASSWORD": None,
    "CODEBUDDY_API_ENDPOINT": "https://www.codebuddy.cn",
    "CODEBUDDY_CREDS_DIR": ".codebuddy_creds",
    "CODEBUDDY_LOG_LEVEL": "INFO",
    "CODEBUDDY_MODELS": (
        "custom:cd-sonnet-4.6,custom:cd-opus-4.7,glm-5.1,glm-5.0,glm-5.0-turbo,glm-5v-turbo,"
        "glm-4.7,minimax-m3-pay,minimax-m2.7,kimi-k2.6,hy3-preview,"
        "deepseek-v4-pro,deepseek-v4-flash,deepseek-v3-2-volc"
    ),
    "CODEBUDDY_ROTATION_COUNT": 1,
    "CODEBUDDY_SSL_VERIFY": "false",
    "CODEBUDDY_CLI_VERSION": "1.0.8",
    "CODEBUDDY_DEFAULT_USER_ID": "b5be3a67-237e-4ee6-9b9a-0b9ecd7b454b",
    "CODEBUDDY_REQUEST_TIMEOUT": 300,
    "CODEBUDDY_CONNECT_TIMEOUT": 30,
}

# --- Core Functions ---

def load_config():
    """
    Loads configuration from all sources into the in-memory cache.
    This should be called once at application startup.
    """
    global _config_cache

    config = _DEFAULT_CONFIG.copy()

    try:
        from dotenv import load_dotenv
        load_dotenv()
        logger.info("Loaded environment variables from .env file.")
    except ImportError:
        logger.warning("python-dotenv not installed, skipping .env file loading.")

    for key in config:
        env_value = os.getenv(key)
        if env_value is not None:
            config[key] = env_value

    if os.path.exists(_CONFIG_JSON_PATH):
        try:
            with open(_CONFIG_JSON_PATH, 'r', encoding='utf-8') as f:
                content = f.read()
                if content:
                    persisted_config = json.loads(content)
                    config.update(persisted_config)
                    logger.info(f"Loaded and merged persisted settings from {_CONFIG_JSON_PATH}.")
        except Exception as e:
            logger.error(f"Error loading {_CONFIG_JSON_PATH}: {e}")

    _config_cache = config
    logger.info("Configuration loaded successfully.")


def _get_config_value(key: str) -> Any:
    return _config_cache.get(key, _DEFAULT_CONFIG.get(key))

def _update_config_value(key: str, value: Any):
    global _config_cache
    _config_cache[key] = value
    # Downgrade to debug to avoid verbose logging in production
    logger.debug(f"Hot-reloaded setting '{key}' to new value.")


def save_config_to_json():
    """
    Saves the entire current in-memory configuration to config.json.
    This is simpler and more robust, ensuring a complete snapshot is always saved.
    This will create the file if it doesn't exist.
    """
    try:
        # Ensure the directory exists before writing the file
        config_dir = os.path.dirname(_CONFIG_JSON_PATH)
        if not os.path.exists(config_dir):
            os.makedirs(config_dir)
            logger.info(f"Created config directory at {config_dir}")

        with open(_CONFIG_JSON_PATH, 'w', encoding='utf-8') as f:
            # Only save keys that are part of the original default config
            # to avoid saving runtime-only variables.
            config_to_save = {key: _config_cache.get(key) for key in _DEFAULT_CONFIG}
            json.dump(config_to_save, f, indent=4)
        logger.info(f"Settings successfully persisted to {_CONFIG_JSON_PATH}.")
    except Exception as e:
        logger.error(f"Failed to save config to {_CONFIG_JSON_PATH}: {e}")
        raise

# --- Public Getter Functions ---

def get_active_config() -> Dict[str, Any]:
    return {key: _config_cache.get(key) for key in _DEFAULT_CONFIG}

def get_server_host() -> str:
    return str(_get_config_value("CODEBUDDY_HOST"))

def get_server_port() -> int:
    return int(_get_config_value("CODEBUDDY_PORT"))

def get_server_password() -> Optional[str]:
    return _get_config_value("CODEBUDDY_PASSWORD")

def get_codebuddy_api_endpoint() -> str:
    return str(_get_config_value("CODEBUDDY_API_ENDPOINT"))

def get_codebuddy_creds_dir() -> str:
    return str(_get_config_value("CODEBUDDY_CREDS_DIR"))

def get_log_level() -> str:
    return str(_get_config_value("CODEBUDDY_LOG_LEVEL")).upper()

def get_available_models() -> list:
    models_str = str(_get_config_value("CODEBUDDY_MODELS"))
    return [model.strip() for model in models_str.split(",")]

def get_rotation_count() -> int:
    return int(_get_config_value("CODEBUDDY_ROTATION_COUNT"))

def get_ssl_verify() -> bool:
    return str(_get_config_value("CODEBUDDY_SSL_VERIFY")).lower() == "true"

def get_cli_version() -> str:
    return str(_get_config_value("CODEBUDDY_CLI_VERSION"))

def get_default_user_id() -> str:
    return str(_get_config_value("CODEBUDDY_DEFAULT_USER_ID"))

def get_request_timeout() -> float:
    return float(_get_config_value("CODEBUDDY_REQUEST_TIMEOUT"))

def get_connect_timeout() -> float:
    return float(_get_config_value("CODEBUDDY_CONNECT_TIMEOUT"))

# --- Public Setter for Hot-Reload ---

def update_settings(new_settings: Dict[str, Any]):
    """Updates the live config and persists it to config.json."""
    for key, value in new_settings.items():
        if key in _config_cache:
            original_type = type(_DEFAULT_CONFIG.get(key, value))
            try:
                if original_type is bool:
                    typed_value: Any = str(value).lower() in ('true', '1', 't', 'y', 'yes')
                elif original_type is type(None):
                    typed_value = value
                else:
                    caster = cast(Callable[[Any], Any], original_type)
                    typed_value = caster(value)
                _update_config_value(key, typed_value)
            except (ValueError, TypeError):
                logger.warning(f"Could not cast new value for '{key}' to {original_type}. Using as string.")
                _update_config_value(key, value)

    save_config_to_json()

# --- Initial Load ---
load_config()

from src.core.logging import apply_log_level  # noqa: E402

apply_log_level(get_log_level())
