import pytest
import yaml

from src.core import config as config_module
from src.core.config import (
    DEFAULT_CONFIG,
    _flat_to_nested,
    _nested_to_flat,
    get_active_config,
    get_available_models,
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


@pytest.fixture
def isolated_config(tmp_path, monkeypatch):
    """Point config at a temp dir and reload, so tests never touch the real config.yaml."""
    cfg_path = tmp_path / "config.yaml"
    monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
    monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", tmp_path / "example.yaml")
    # Write a usable example so _ensure_config_file can copy it.
    (tmp_path / "example.yaml").write_text(yaml.safe_dump(DEFAULT_CONFIG, sort_keys=False), encoding="utf-8")
    config_module.load_config()
    yield cfg_path
    # Restore real config for subsequent tests.
    config_module.load_config()


class TestConfigDefaults:
    def test_defaults_match_expected(self):
        assert get_server_host() == DEFAULT_CONFIG["server"]["host"]
        assert get_server_port() == DEFAULT_CONFIG["server"]["port"]
        assert get_log_level() == DEFAULT_CONFIG["logging"]["level"].upper()
        assert get_log_rotation() == DEFAULT_CONFIG["logging"]["rotation"]
        assert get_log_retention() == DEFAULT_CONFIG["logging"]["retention"]
        assert get_log_compression() == DEFAULT_CONFIG["logging"]["compression"]

    def test_get_log_level_uppercased(self):
        assert get_log_level() == get_log_level().upper()

    def test_get_available_models_is_list(self):
        models = get_available_models()
        assert isinstance(models, list)
        assert len(models) > 0

    def test_get_ssl_verify_is_bool(self):
        assert isinstance(get_ssl_verify(), bool)

    def test_get_active_config_has_flat_keys(self):
        config = get_active_config()
        assert "CODEBUDDY_HOST" in config
        assert "CODEBUDDY_PORT" in config
        assert "CODEBUDDY_LOG_LEVEL" in config
        assert "CODEBUDDY_LOG_ROTATION" in config


class TestConfigHotReload:
    def test_default_models_under_isolated_config(self, isolated_config):
        assert get_available_models() == DEFAULT_CONFIG["codebuddy"]["models"]

    def test_update_and_read_back(self, isolated_config):
        original = get_rotation_count()
        update_settings({"CODEBUDDY_ROTATION_COUNT": original + 100})
        assert get_rotation_count() == original + 100

    def test_update_models(self, isolated_config):
        update_settings({"CODEBUDDY_MODELS": "model-a,model-b"})
        assert get_available_models() == ["model-a", "model-b"]

    def test_update_log_level(self, isolated_config):
        update_settings({"CODEBUDDY_LOG_LEVEL": "WARNING"})
        assert get_log_level() == "WARNING"

    def test_update_persists_to_yaml(self, isolated_config):
        update_settings({"CODEBUDDY_LOG_ROTATION": "50 MB"})
        on_disk = yaml.safe_load(isolated_config.read_text(encoding="utf-8"))
        assert on_disk["logging"]["rotation"] == "50 MB"

    def test_update_empty_models(self, isolated_config):
        update_settings({"CODEBUDDY_MODELS": ""})
        assert get_available_models() == []

    def test_update_password_none_when_empty(self, isolated_config):
        update_settings({"CODEBUDDY_PASSWORD": ""})
        from src.core.config import get_server_password
        assert get_server_password() is None


class TestTypeBoundaries:
    def test_bool_string_false_variants(self):
        for falsy in ("false", "0", "no", "off", "anything-else"):
            nested = _flat_to_nested({"CODEBUDDY_SSL_VERIFY": falsy})
            assert nested["http"]["ssl_verify"] is False, falsy

    def test_bool_string_true_variants(self):
        for truthy in ("true", "1", "t", "y", "yes", "on"):
            nested = _flat_to_nested({"CODEBUDDY_SSL_VERIFY": truthy})
            assert nested["http"]["ssl_verify"] is True, truthy

    def test_int_zero(self):
        nested = _flat_to_nested({"CODEBUDDY_ROTATION_COUNT": "0"})
        assert nested["codebuddy"]["credential_rotation_count"] == 0

    def test_int_conversion_failure_keeps_raw(self):
        nested = _flat_to_nested({"CODEBUDDY_PORT": "not-a-number"})
        # Falls back to raw value rather than crashing.
        assert nested["server"]["port"] == "not-a-number"

    def test_compression_none_normalization(self):
        for val in ("", "null", "none"):
            nested = _flat_to_nested({"CODEBUDDY_LOG_COMPRESSION": val})
            # _flat_to_nested stores the string; get_log_compression normalizes.
            from src.core.config import get_log_compression as _glc
            # Simulate cache population
            config_module._config_cache.setdefault("logging", {})["compression"] = nested["logging"]["compression"]
            assert _glc() is None, val


class TestFlatNestedConversion:
    def test_roundtrip_all_fields(self):
        flat = _nested_to_flat(DEFAULT_CONFIG)
        nested = _flat_to_nested(flat)
        assert nested == DEFAULT_CONFIG

    def test_flat_to_nested_models_strips_spaces(self):
        nested = _flat_to_nested({"CODEBUDDY_MODELS": "a, b ,c"})
        assert nested["codebuddy"]["models"] == ["a", "b", "c"]

    def test_flat_to_nested_ignores_unknown(self):
        assert _flat_to_nested({"UNKNOWN_KEY": "x"}) == {}

    def test_nested_to_flat_is_all_strings(self):
        flat = _nested_to_flat(DEFAULT_CONFIG)
        for key, value in flat.items():
            assert isinstance(value, str), f"{key} is {type(value).__name__}"


class TestLoadConfigRobustness:
    def test_ensure_config_file_from_example(self, tmp_path, monkeypatch):
        cfg_path = tmp_path / "config.yaml"
        example_path = tmp_path / "example.yaml"
        example_path.write_text("server:\n  host: 1.2.3.4\n", encoding="utf-8")
        monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
        monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", example_path)
        config_module.load_config()
        assert cfg_path.exists()
        assert get_server_host() == "1.2.3.4"

    def test_corrupt_yaml_falls_back_to_defaults(self, tmp_path, monkeypatch):
        cfg_path = tmp_path / "config.yaml"
        cfg_path.write_text("server: [unclosed", encoding="utf-8")
        monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
        config_module.load_config()
        # Defaults used, no crash.
        assert get_server_port() == DEFAULT_CONFIG["server"]["port"]
        # DEFAULT_CONFIG not mutated by the fallback.
        assert DEFAULT_CONFIG["server"]["port"] == 8111

    def test_corrupt_yaml_does_not_mutate_default_config(self, tmp_path, monkeypatch):
        cfg_path = tmp_path / "config.yaml"
        cfg_path.write_text("server: [unclosed", encoding="utf-8")
        monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
        config_module.load_config()
        config_module._config_cache["server"]["port"] = 9999
        assert DEFAULT_CONFIG["server"]["port"] == 8111

    def test_legacy_json_migration(self, tmp_path, monkeypatch):
        import json
        cfg_path = tmp_path / "config.yaml"
        json_path = tmp_path / "config.json"
        json_path.write_text(json.dumps({"CODEBUDDY_ROTATION_COUNT": 42}), encoding="utf-8")
        monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
        monkeypatch.setattr(config_module, "_LEGACY_CONFIG_JSON_PATH", json_path)
        monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", tmp_path / "example.yaml")
        config_module.load_config()
        assert cfg_path.exists()
        assert not json_path.exists()  # migrated away
        assert get_rotation_count() == 42

    def test_first_run_generates_random_password(self, tmp_path, monkeypatch):
        from src.core.config import get_server_password

        cfg_path = tmp_path / "config.yaml"
        example_path = tmp_path / "example.yaml"
        example_path.write_text(
            "server:\n  host: 127.0.0.1\n  port: 8111\n  password: null\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
        monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", example_path)
        config_module.load_config()
        # Password must be a non-empty random string, not null.
        password = get_server_password()
        assert isinstance(password, str)
        assert len(password) >= 8
        # Written to the file.
        on_disk = cfg_path.read_text(encoding="utf-8")
        assert f"password: {password}" in on_disk

    def test_first_run_password_is_random_each_time(self, tmp_path, monkeypatch):
        from src.core.config import get_server_password

        passwords = []
        for i in range(2):
            cfg_path = tmp_path / f"config_{i}.yaml"
            example_path = tmp_path / f"example_{i}.yaml"
            example_path.write_text("server:\n  password: null\n", encoding="utf-8")
            monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
            monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", example_path)
            config_module.load_config()
            passwords.append(get_server_password())
        assert passwords[0] != passwords[1]

    def test_existing_config_password_not_overwritten(self, tmp_path, monkeypatch):
        from src.core.config import get_server_password

        cfg_path = tmp_path / "config.yaml"
        cfg_path.write_text("server:\n  password: my-secret\n", encoding="utf-8")
        monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
        monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", tmp_path / "example.yaml")
        config_module.load_config()
        assert get_server_password() == "my-secret"

    def test_existing_config_with_null_password_generates_one(self, tmp_path, monkeypatch):
        """Covers the deploy-script flow: template copied verbatim (password: null),
        Python then generates a password on load."""
        from src.core.config import get_server_password

        cfg_path = tmp_path / "config.yaml"
        # Mimics `cp config.example.yaml config/config.yaml` (password: null, file exists).
        cfg_path.write_text(
            "server:\n  host: 0.0.0.0\n  port: 8111\n  password: null\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
        monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", tmp_path / "example.yaml")
        config_module.load_config()
        password = get_server_password()
        assert isinstance(password, str)
        assert len(password) >= 8
        # Persisted to the file, replacing the null line.
        on_disk = cfg_path.read_text(encoding="utf-8")
        assert f"password: {password}" in on_disk
        assert "password: null" not in on_disk

