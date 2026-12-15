"""FR-AUTH-007, NFR-SEC-008, FR-AUTH-008: hash delle password e token."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr

from chatbot_aziendale.config import Settings
from chatbot_aziendale.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_is_argon2id_salted_and_not_plaintext() -> None:
    h1, h2 = hash_password("Password-123"), hash_password("Password-123")
    assert h1.startswith("$argon2id$")
    assert "Password-123" not in h1
    assert h1 != h2  # salt casuale


def test_verify_password() -> None:
    h = hash_password("Password-123")
    assert verify_password("Password-123", h)
    assert not verify_password("password-123", h)
    assert not verify_password("Password-123", None)
    assert not verify_password("Password-123", "non-un-hash")


def test_token_roundtrip(settings: Settings) -> None:
    uid = uuid.uuid4()
    token, expires_at = create_access_token(settings, user_id=uid, role="admin", token_version=3)
    claims = decode_access_token(settings, token)
    assert claims.user_id == uid
    assert claims.role == "admin"
    assert claims.token_version == 3
    assert abs((claims.expires_at - expires_at).total_seconds()) < 1


def test_token_duration_is_configurable(settings: Settings) -> None:
    s = settings.model_copy(update={"jwt_expire_minutes": 5})
    _, expires_at = create_access_token(s, user_id=uuid.uuid4(), role="user", token_version=0)
    assert timedelta(minutes=4) < expires_at - datetime.now(UTC) <= timedelta(minutes=5)


def test_token_signed_with_other_secret_is_rejected(settings: Settings) -> None:
    other = settings.model_copy(
        update={"jwt_secret": SecretStr("un-altro-segreto-lungo-almeno-32-byte")}
    )
    token, _ = create_access_token(other, user_id=uuid.uuid4(), role="user", token_version=0)
    with pytest.raises(InvalidTokenError):
        decode_access_token(settings, token)


def test_expired_token_is_rejected(settings: Settings) -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "ver": 0, "typ": "access", "iat": past, "exp": past},
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(settings, token)


@pytest.mark.parametrize("token", ["", "abc", "a.b.c"])
def test_garbage_token_is_rejected(settings: Settings, token: str) -> None:
    with pytest.raises(InvalidTokenError):
        decode_access_token(settings, token)


def test_unsigned_token_is_rejected(settings: Settings) -> None:
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "ver": 0, "typ": "access", "iat": 0, "exp": 9999999999},
        key=None,
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(settings, token)
