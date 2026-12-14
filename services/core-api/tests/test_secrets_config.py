"""Secret injection and production refusal of plaintext defaults.

Secrets may arrive as ``NAME_FILE`` (a file the platform secret store mounts) instead of a
plaintext environment value; production refuses repository defaults and placeholder values. See
docs/03-security-privacy/SECRETS_AND_SIGNING_KEYS.md.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from taleem_core.platform.config import (
    DEFAULT_OFFLINE_SIGNING_SEED,
    SECRET_SETTINGS,
    Environment,
    InsecureConfigurationError,
    SecretFileError,
    Settings,
    _assert_production_safe,
    load_settings,
)

REAL_SEED = "22" * 32
OFFLINE_SEED = "11" * 32


def _clear(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRET_SETTINGS:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"{name}_FILE", raising=False)


def _prod(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": Environment.PRODUCTION,
        "data_kek_hex": "5c" * 32,  # a real (non-development) data KEK (alembic 0035)
        "jwt_signing_seed_hex": REAL_SEED,
        "database_url": "postgresql+psycopg://taleem@db.internal/taleem?sslmode=verify-full",
        "offline_signing_seed_hex": OFFLINE_SEED,
    }
    return Settings(**{**base, **overrides})  # type: ignore[arg-type]


def test_a_secret_is_read_from_its_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _clear(monkeypatch)
    seed_file = tmp_path / "jwt_seed"
    seed_file.write_text(REAL_SEED + "\n", encoding="utf-8")  # mounted secrets end in a newline
    monkeypatch.setenv("TALEEM_JWT_SIGNING_SEED_FILE", str(seed_file))
    db_file = tmp_path / "db_url"
    db_file.write_text("postgresql+psycopg://u:s3cr3t-from-store@h/db", encoding="utf-8")
    monkeypatch.setenv("TALEEM_DATABASE_URL_FILE", str(db_file))
    settings = Settings()
    assert settings.jwt_signing_seed_hex == REAL_SEED
    assert settings.database_url.endswith("@h/db")


def test_setting_both_the_value_and_the_file_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear(monkeypatch)
    secret = tmp_path / "s"
    secret.write_text(REAL_SEED, encoding="utf-8")
    monkeypatch.setenv("TALEEM_JWT_SIGNING_SEED", REAL_SEED)
    monkeypatch.setenv("TALEEM_JWT_SIGNING_SEED_FILE", str(secret))
    with pytest.raises(SecretFileError, match="set exactly one"):
        Settings()


def test_an_unreadable_secret_file_fails_closed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear(monkeypatch)
    monkeypatch.setenv("TALEEM_OFFLINE_SIGNING_SEED_FILE", str(tmp_path / "missing"))
    with pytest.raises(SecretFileError, match="unreadable"):
        load_settings()


def test_secret_values_never_appear_in_the_settings_repr() -> None:
    settings = _prod(
        database_url="postgresql+psycopg://u:hunter2-db@h/db", ai_anthropic_api_key="sk-xyz"
    )
    text = repr(settings)
    for secret in (REAL_SEED, OFFLINE_SEED, "hunter2-db", "sk-xyz"):
        assert secret not in text


def test_a_hardened_production_configuration_boots() -> None:
    _assert_production_safe(_prod())


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        # The docker-compose development password, wherever it is copied to.
        (
            {"database_url": "postgresql+psycopg://taleem:local-dev-only@db/taleem"},
            "placeholder password",
        ),
        ({"database_url": "postgresql+psycopg://u:CHANGEME@db/taleem"}, "placeholder password"),
        ({"database_url": "postgresql+psycopg://u:p4ss@db/t?sslmode=disable"}, "sslmode"),
        ({"jwt_signing_seed_hex": DEFAULT_OFFLINE_SIGNING_SEED}, "well-known development seed"),
        ({"offline_signing_seed_hex": DEFAULT_OFFLINE_SIGNING_SEED}, "built-in default"),
        ({"jwt_signing_seed_hex": OFFLINE_SEED}, "key separation"),
        ({"jwt_signing_seed_hex": ""}, "TALEEM_JWT_SIGNING_SEED is unset"),
        ({"ai_anthropic_api_key": "changeme"}, "placeholder value"),
        ({"cors_allowed_origins_csv": "*"}, "not an exact https:// origin"),
        ({"cors_allowed_origins_csv": "http://app.example"}, "not an exact https:// origin"),
        ({"cors_allowed_origins_csv": "https://*.example"}, "not an exact https:// origin"),
    ],
)
def test_production_refuses_plaintext_defaults(overrides: dict[str, object], match: str) -> None:
    with pytest.raises(InsecureConfigurationError, match=match):
        _assert_production_safe(_prod(**overrides))


def test_development_keeps_its_defaults() -> None:
    """Local and CI are unaffected: the refusals are production-only."""
    _assert_production_safe(
        Settings(
            environment=Environment.LOCAL,
            database_url="postgresql+psycopg://taleem:local-dev-only@localhost/taleem",
            cors_allowed_origins_csv="http://localhost:13000",
        )
    )
