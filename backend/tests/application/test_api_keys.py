from datetime import UTC, datetime, timedelta

import pytest

from app.application.use_cases.authenticate_api_key import AuthenticateApiKey
from app.application.use_cases.manage_api_keys import ManageApiKeys
from app.domain.access.api_key import ApiKeyState, format_key, parse_key_id
from app.domain.exceptions import (
    ApiKeyNotFoundError,
    InvalidApiKeyError,
    PersistenceUnavailableError,
    UnauthorizedApiKeyError,
)
from tests.fakes.in_memory_api_key_repository import InMemoryApiKeyRepository


class Now:
    def __init__(self) -> None:
        self.value = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.value


@pytest.fixture
def setup():
    repo, now = InMemoryApiKeyRepository(), Now()
    return repo, now, ManageApiKeys(repo, now), AuthenticateApiKey(repo, now)


def test_a_created_key_authenticates_and_is_not_stored(setup):
    repo, _, manage, authenticate = setup
    key, presented = manage.create("laptop")
    assert authenticate.execute(presented) == key.key_id == parse_key_id(presented)
    secret = presented.split("_", 2)[2]
    assert key.digest != presented
    assert secret not in repr(repo.rows)


def _refused(authenticate, presented) -> str:
    with pytest.raises(UnauthorizedApiKeyError) as info:
        authenticate.execute(presented)
    return str(info.value)


def test_every_refusal_reads_the_same(setup):
    _, now, manage, authenticate = setup
    revoked, revoked_key = manage.create("a")
    manage.revoke(revoked.key_id)
    _, expired_key = manage.create("b", expires_days=1)
    now.value += timedelta(days=1)
    good, _ = manage.create("c")
    messages = {
        _refused(authenticate, presented)
        for presented in (
            format_key(good.key_id, "x" * 43),
            format_key("ffffffff", "x" * 43),
            "not-a-key",
            "",
            revoked_key,
            expired_key,
        )
    }
    assert len(messages) == 1


@pytest.mark.parametrize("days", [0, -1, 10**9])
def test_a_bad_lifetime_stores_nothing(setup, days):
    repo, _, manage, _ = setup
    with pytest.raises(InvalidApiKeyError):
        manage.create("a", expires_days=days)
    assert repo.rows == {}


def test_list_reports_states_and_revoke_needs_a_known_id(setup):
    _, _, manage, _ = setup
    key, _ = manage.create("a")
    assert manage.list() == [(key, ApiKeyState.ACTIVE)]
    assert manage.count_active() == 1
    with pytest.raises(ApiKeyNotFoundError):
        manage.revoke("ffffffff")


def test_a_taken_id_is_not_reused(setup, monkeypatch):
    repo, _, manage, _ = setup
    ids = iter(["aaaaaaaa", "aaaaaaaa", "bbbbbbbb"])
    monkeypatch.setattr("secrets.token_hex", lambda _n: next(ids))
    manage.create("a")
    second, _ = manage.create("b")
    assert second.key_id == "bbbbbbbb" and len(repo.rows) == 2


def test_an_outage_is_not_a_refusal():
    authenticate = AuthenticateApiKey(InMemoryApiKeyRepository(fail=True), Now())
    with pytest.raises(PersistenceUnavailableError):
        authenticate.execute(format_key("0a1b2c3d", "x" * 43))
