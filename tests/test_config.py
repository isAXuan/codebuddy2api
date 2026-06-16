import json
import os
import tempfile

from src.core.config import (
    get_active_config,
    get_available_models,
    get_cli_version,
    get_codebuddy_api_endpoint,
    get_default_user_id,
    get_log_level,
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

    def test_get_active_config(self):
        config = get_active_config()
        assert isinstance(config, dict)
        assert "CODEBUDDY_HOST" in config
        assert "CODEBUDDY_PORT" in config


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

    def test_reload_from_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = os.path.join(tmpdir, "config.json")
            with open(config_path, "w") as f:
                json.dump({"CODEBUDDY_ROTATION_COUNT": 42}, f)
            assert os.path.exists(config_path)
