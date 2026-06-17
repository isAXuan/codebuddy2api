
from src.core.config import (
    DEFAULT_CONFIG,
    _flat_to_nested,
    _nested_to_flat,
    get_active_config,
    get_available_models,
    get_cli_version,
    get_codebuddy_api_endpoint,
    get_connect_timeout,
    get_default_user_id,
    get_log_compression,
    get_log_level,
    get_log_retention,
    get_log_rotation,
    get_rotation_count,
    get_server_host,
    get_server_port,
    get_ssl_verify,
    update_settings,
)


class TestConfigDefaults:
    def test_get_server_host(self):
        assert isinstance(get_server_host(), str)

    def test_get_server_port(self):
        assert isinstance(get_server_port(), int)

    def test_get_log_level(self):
        assert get_log_level() in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

    def test_get_api_endpoint(self):
        assert get_codebuddy_api_endpoint().startswith("https://")

    def test_get_available_models(self):
        models = get_available_models()
        assert isinstance(models, list)
        assert len(models) > 0

    def test_get_rotation_count(self):
        assert isinstance(get_rotation_count(), int)

    def test_get_ssl_verify(self):
        assert isinstance(get_ssl_verify(), bool)

    def test_get_cli_version(self):
        assert isinstance(get_cli_version(), str)

    def test_get_default_user_id(self):
        assert isinstance(get_default_user_id(), str)

    def test_get_log_params(self):
        assert isinstance(get_log_rotation(), str)
        assert isinstance(get_log_retention(), str)
        assert get_log_compression() is None or isinstance(get_log_compression(), str)

    def test_get_connect_timeout(self):
        assert isinstance(get_connect_timeout(), (int, float))

    def test_get_active_config_has_flat_keys(self):
        config = get_active_config()
        assert isinstance(config, dict)
        assert "CODEBUDDY_HOST" in config
        assert "CODEBUDDY_PORT" in config
        assert "CODEBUDDY_LOG_LEVEL" in config
        assert "CODEBUDDY_LOG_ROTATION" in config


class TestConfigHotReload:
    def test_update_and_read_back(self):
        original = get_rotation_count()
        new_value = original + 100
        try:
            update_settings({"CODEBUDDY_ROTATION_COUNT": new_value})
            assert get_rotation_count() == new_value
        finally:
            update_settings({"CODEBUDDY_ROTATION_COUNT": original})
            assert get_rotation_count() == original

    def test_update_models(self):
        original = get_available_models()
        try:
            update_settings({"CODEBUDDY_MODELS": "model-a,model-b"})
            assert get_available_models() == ["model-a", "model-b"]
        finally:
            update_settings({"CODEBUDDY_MODELS": ",".join(original)})
            assert get_available_models() == original

    def test_update_log_level(self):
        original = get_log_level()
        try:
            update_settings({"CODEBUDDY_LOG_LEVEL": "WARNING"})
            assert get_log_level() == "WARNING"
        finally:
            update_settings({"CODEBUDDY_LOG_LEVEL": original})
            assert get_log_level() == original

    def test_update_log_rotation(self):
        original = get_log_rotation()
        try:
            update_settings({"CODEBUDDY_LOG_ROTATION": "50 MB"})
            assert get_log_rotation() == "50 MB"
        finally:
            update_settings({"CODEBUDDY_LOG_ROTATION": original})
            assert get_log_rotation() == original


class TestFlatNestedConversion:
    def test_roundtrip(self):
        flat = _nested_to_flat(DEFAULT_CONFIG)
        nested = _flat_to_nested(flat)
        # models round-trips through comma string
        assert nested["codebuddy"]["models"] == DEFAULT_CONFIG["codebuddy"]["models"]
        assert nested["server"]["host"] == DEFAULT_CONFIG["server"]["host"]
        assert nested["logging"]["level"] == DEFAULT_CONFIG["logging"]["level"]

    def test_flat_to_nested_models(self):
        nested = _flat_to_nested({"CODEBUDDY_MODELS": "a, b ,c"})
        assert nested["codebuddy"]["models"] == ["a", "b", "c"]

    def test_flat_to_nested_ignores_unknown(self):
        nested = _flat_to_nested({"UNKNOWN_KEY": "x"})
        assert nested == {}
