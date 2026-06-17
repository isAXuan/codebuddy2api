"""End-to-end tests for the settings router (config.yaml hot-reload)."""
import pytest
import yaml
from fastapi.testclient import TestClient

from src.core import config as config_module
from src.core.config import DEFAULT_CONFIG


@pytest.fixture
def app_client(tmp_path, monkeypatch):
    """Boot the app against an isolated temp config so tests never touch the real one."""
    cfg_path = tmp_path / "config.yaml"
    example_path = tmp_path / "example.yaml"
    example_path.write_text(yaml.safe_dump(DEFAULT_CONFIG, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(config_module, "_CONFIG_YAML_PATH", cfg_path)
    monkeypatch.setattr(config_module, "_CONFIG_EXAMPLE_PATH", example_path)
    # Set a known password for auth.
    config_module.load_config()
    config_module._config_cache["server"]["password"] = "test-pw"
    config_module.save_config_to_yaml()

    # Avoid real httpx client rebuilds during settings saves.
    async def _noop_rebuild():
        return None

    import src.api.routers.settings as settings_router
    monkeypatch.setattr(settings_router, "rebuild_http_client", _noop_rebuild)

    from src.main import create_app
    app = create_app()
    with TestClient(app) as client:
        yield client

    # Restore real config for other tests.
    config_module.load_config()


_AUTH = {"Authorization": "Bearer test-pw"}


class TestSettingsRouter:
    def test_get_settings_returns_flat_keys(self, app_client):
        resp = app_client.get("/api/settings", headers=_AUTH)
        assert resp.status_code == 200
        data = resp.json()
        assert "settings" in data and "labels" in data
        settings = data["settings"]
        assert "CODEBUDDY_LOG_LEVEL" in settings
        assert "CODEBUDDY_LOG_ROTATION" in settings
        assert "CODEBUDDY_LOG_RETENTION" in settings
        assert "CODEBUDDY_LOG_COMPRESSION" in settings

    def test_get_settings_requires_auth(self, app_client):
        assert app_client.get("/api/settings").status_code == 403

    def test_post_log_level_persists_and_hot_reloads(self, app_client, monkeypatch):
        reloaded = {"called": False}

        def fake_apply(level):
            reloaded["called"] = True
            reloaded["level"] = level

        import src.api.routers.settings as settings_router
        monkeypatch.setattr(settings_router, "apply_log_level", fake_apply)

        resp = app_client.post(
            "/api/settings",
            headers={**_AUTH, "Content-Type": "application/json"},
            json={"settings": {"CODEBUDDY_LOG_LEVEL": "ERROR"}},
        )
        assert resp.status_code == 200
        assert reloaded["called"] is True
        assert reloaded["level"] == "ERROR"
        # Persisted to disk.
        on_disk = yaml.safe_load(config_module._CONFIG_YAML_PATH.read_text(encoding="utf-8"))
        assert on_disk["logging"]["level"] == "ERROR"

    def test_post_non_log_key_does_not_reload_handlers(self, app_client, monkeypatch):
        reloaded = {"called": False}
        import src.api.routers.settings as settings_router
        monkeypatch.setattr(
            settings_router, "apply_log_level", lambda lvl: reloaded.__setitem__("called", True)
        )

        resp = app_client.post(
            "/api/settings",
            headers={**_AUTH, "Content-Type": "application/json"},
            # Changing rotation count (credential, not log) should not rebuild handlers.
            json={"settings": {"CODEBUDDY_ROTATION_COUNT": "5"}},
        )
        assert resp.status_code == 200
        assert reloaded["called"] is False
