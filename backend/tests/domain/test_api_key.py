import hashlib
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.access.api_key import (
    ApiKey,
    ApiKeyState,
    digest_key,
    format_key,
    parse_key_id,
    validate_name,
)
from app.domain.exceptions import InvalidApiKeyError

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def _key(**kwargs) -> ApiKey:
    return ApiKey(key_id="0a1b2c3d", name="laptop", digest="d", created_at=NOW, **kwargs)


def test_key_id_parses_when_the_secret_has_underscores_and_hyphens():
    assert parse_key_id(format_key("0a1b2c3d", "a_b-" * 4)) == "0a1b2c3d"


@pytest.mark.parametrize(
    "presented",
    [
        "",
        "ifx_",
        "ifx_0a1b2c3d",
        "ifx_0a1b2c3d_",
        "ifx_XYZ_abc",
        "abc_0a1b2c3d_abc",
        "ifx_0A1B2C3D_abc",
    ],
)
def test_malformed_keys_have_no_id(presented):
    assert parse_key_id(presented) is None


def test_state():
    assert _key().state(NOW) is ApiKeyState.ACTIVE
    expires = NOW + timedelta(seconds=1)
    assert _key(expires_at=expires).state(NOW) is ApiKeyState.ACTIVE
    assert _key(expires_at=expires).state(expires) is ApiKeyState.EXPIRED
    assert _key(expires_at=NOW, revoked_at=NOW).state(NOW) is ApiKeyState.REVOKED


def test_digest_is_sha256_hex():
    presented = format_key("0a1b2c3d", "a_b-" * 4)
    assert digest_key(presented) == hashlib.sha256(presented.encode()).hexdigest()
    assert len(digest_key(presented)) == 64


@pytest.mark.parametrize("name", ["", "   ", "x" * 65, "a\nb"])
def test_name_is_1_to_64_characters(name):
    with pytest.raises(InvalidApiKeyError):
        validate_name(name)


def test_name_is_trimmed():
    assert validate_name(" laptop ") == "laptop"
