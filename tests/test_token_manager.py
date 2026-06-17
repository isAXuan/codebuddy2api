import tempfile

import pytest

from src.providers.codebuddy.token_manager import CodeBuddyTokenManager
from src.services.stats import UsageStatsManager


class TestTokenManagerNoCredentials:
    @pytest.mark.asyncio
    async def test_no_credentials(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            usage_stats = UsageStatsManager()
            tm = CodeBuddyTokenManager(creds_dir=tmpdir, usage_stats=usage_stats)
            assert await tm.get_next_credential() is None
            assert tm.get_all_credentials() == []
            assert tm.get_credentials_info() == []


class TestTokenManagerWithCredentials:
    def _create_manager(self, tmpdir: str):
        usage_stats = UsageStatsManager()
        tm = CodeBuddyTokenManager(creds_dir=tmpdir, usage_stats=usage_stats)
        return tm

    @pytest.mark.asyncio
    async def test_add_and_get_credential(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            tm.add_credential("test_token_123", user_id="user1")
            cred = await tm.get_next_credential()
            assert cred is not None
            assert cred["bearer_token"] == "test_token_123"
            assert cred["user_id"] == "user1"

    @pytest.mark.asyncio
    async def test_add_credential_with_data(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            data = {
                "bearer_token": "bt_abc",
                "user_id": "user2",
                "token_type": "Bearer",
                "expires_in": 3600,
            }
            assert tm.add_credential_with_data(data, filename="test_cred.json")
            cred = await tm.get_next_credential()
            assert cred is not None
            assert cred["bearer_token"] == "bt_abc"

    @pytest.mark.asyncio
    async def test_delete_credential(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            tm.add_credential("token1", user_id="u1")
            tm.add_credential("token2", user_id="u2")
            assert len(tm.get_all_credentials()) == 2
            assert await tm.delete_credential_by_index(0)
            assert len(tm.get_all_credentials()) == 1

    @pytest.mark.asyncio
    async def test_delete_invalid_index(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            assert not await tm.delete_credential_by_index(99)

    @pytest.mark.asyncio
    async def test_manual_selection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            tm.add_credential("token1", user_id="u1")
            tm.add_credential("token2", user_id="u2")
            await tm.set_manual_credential(1)
            cred = await tm.get_next_credential()
            assert cred is not None
            assert cred["bearer_token"] == "token2"

    @pytest.mark.asyncio
    async def test_clear_manual_selection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            tm.add_credential("token1", user_id="u1")
            tm.add_credential("token2", user_id="u2")
            await tm.set_manual_credential(1)
            await tm.clear_manual_selection()
            cred = await tm.get_next_credential()
            assert cred is not None

    @pytest.mark.asyncio
    async def test_auto_rotation_toggle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            assert tm.auto_rotation_enabled is True
            await tm.toggle_auto_rotation()
            assert tm.auto_rotation_enabled is False
            await tm.toggle_auto_rotation()
            assert tm.auto_rotation_enabled is True

    def test_get_credentials_info(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            tm.add_credential("token1", user_id="u1")
            info = tm.get_credentials_info()
            assert len(info) == 1
            assert info[0]["user_id"] == "u1"
            assert info[0]["has_token"] is True

    def test_is_token_expired_no_expiry_info(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tm = self._create_manager(tmpdir)
            tm.add_credential("token1", user_id="u1")
            cred = tm.get_all_credentials()[0]
            assert tm.is_token_expired(cred) is False
