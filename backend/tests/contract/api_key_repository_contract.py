from datetime import UTC, datetime, timedelta

from app.domain.access.api_key import ApiKey

T0 = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)


def api_key(key_id="0a1b2c3d", minutes=0, **kwargs):
    return ApiKey(
        key_id=key_id,
        name="laptop",
        digest="d" * 64,
        created_at=T0 + timedelta(minutes=minutes),
        **kwargs,
    )


class ApiKeyRepositoryContract:
    def make_repo(self, tmp_path):
        raise NotImplementedError

    def test_add_then_get_round_trips_with_utc_times(self, tmp_path):
        repo = self.make_repo(tmp_path)
        key = api_key(expires_at=T0 + timedelta(days=1))
        repo.add(key)
        assert repo.get(key.key_id) == key
        assert repo.get("ffffffff") is None

    def test_list_is_newest_first_with_ties_by_id(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.add(api_key("aaaaaaaa"))
        repo.add(api_key("cccccccc", minutes=2))
        repo.add(api_key("bbbbbbbb", minutes=2))
        assert [k.key_id for k in repo.list()] == ["bbbbbbbb", "cccccccc", "aaaaaaaa"]

    def test_revoke_keeps_the_first_time(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.add(api_key())
        first = T0 + timedelta(hours=1)
        assert repo.revoke("0a1b2c3d", first) is True
        assert repo.revoke("0a1b2c3d", first + timedelta(hours=1)) is True
        assert repo.get("0a1b2c3d").revoked_at == first
        assert repo.revoke("ffffffff", first) is False

    def test_count_active_excludes_revoked_and_expired(self, tmp_path):
        repo = self.make_repo(tmp_path)
        repo.add(api_key("aaaaaaaa"))
        repo.add(api_key("bbbbbbbb", expires_at=T0 + timedelta(days=1)))
        repo.add(api_key("cccccccc", expires_at=T0))
        repo.add(api_key("dddddddd", revoked_at=T0))
        assert repo.count_active(T0) == 2
