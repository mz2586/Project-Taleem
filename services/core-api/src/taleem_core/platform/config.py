"""12-Factor configuration (pure-stdlib).

Config comes from the environment only (12-Factor III). No secrets in code.
A typed, immutable settings object is built once at startup.
See docs/07-engineering/41-coding-standards.md and 04-non-functional-requirements.md (MNT-06).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import parse_qs, urlsplit

# Development default kid for the seed-held token key. A KMS-held key left on this default is
# published under its RFC 7638 thumbprint instead (auth/setup.py), so each key version differs.
DEFAULT_JWT_SIGNING_KID = "taleem-ed25519-1"


class Environment(StrEnum):
    LOCAL = "local"
    CI = "ci"
    STAGING = "staging"
    PRODUCTION = "production"


def _get(name: str, default: str) -> str:
    return os.environ.get(name, default)


class SecretFileError(RuntimeError):
    """A ``*_FILE`` secret reference is set but cannot be used (fail closed)."""


# Settings that carry secret material. Each may be injected as ``NAME_FILE=/path`` instead of a
# plaintext environment value: the platform secret store mounts the secret as a file (Kubernetes /
# Docker secrets, a Cloud Run secret volume, an ECS / Container Apps secret mount). See
# docs/03-security-privacy/SECRETS_AND_SIGNING_KEYS.md.
SECRET_SETTINGS: tuple[str, ...] = (
    "TALEEM_JWT_SIGNING_SEED",
    "TALEEM_OFFLINE_SIGNING_SEED",
    "TALEEM_DATABASE_URL",
    "TALEEM_AI_ANTHROPIC_API_KEY",
    "TALEEM_JWT_DEV_SECRET",
    "TALEEM_DATA_KEK",
)


def _get_secret(name: str, default: str) -> str:
    """A secret setting: ``NAME_FILE`` (file contents, trailing newline stripped) if set, else
    ``NAME``, else ``default``. Setting both is ambiguous and refused."""
    path = os.environ.get(f"{name}_FILE", "").strip()
    if not path:
        return os.environ.get(name, default)
    if name in os.environ:
        raise SecretFileError(f"both {name} and {name}_FILE are set; set exactly one")
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().rstrip("\r\n")
    except OSError as exc:
        raise SecretFileError(f"{name}_FILE is set but unreadable ({type(exc).__name__})") from None


def _get_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable application settings, sourced from the environment."""

    environment: Environment = field(
        default_factory=lambda: Environment(_get("TALEEM_ENV", "local"))
    )
    service_name: str = field(default_factory=lambda: _get("TALEEM_SERVICE_NAME", "core-api"))
    log_level: str = field(default_factory=lambda: _get("TALEEM_LOG_LEVEL", "INFO"))
    default_locale: str = field(default_factory=lambda: _get("TALEEM_DEFAULT_LOCALE", "ur"))
    # Feature flags may be seeded from env as CSV of enabled flag keys.
    enabled_flags_csv: str = field(default_factory=lambda: _get("TALEEM_ENABLED_FLAGS", ""))
    metrics_enabled: bool = field(default_factory=lambda: _get_bool("TALEEM_METRICS_ENABLED", True))
    tracing_enabled: bool = field(default_factory=lambda: _get_bool("TALEEM_TRACING_ENABLED", True))
    # Auth (dev/test only): HS256 verification secret — a placeholder for the walking skeleton.
    # Rejected in production, which is asymmetric-only (below).
    jwt_dev_secret: str = field(
        default_factory=lambda: _get_secret("TALEEM_JWT_DEV_SECRET", "dev-only-not-secret"),
        repr=False,
    )
    # Auth (production): asymmetric token signing/verification — Ed25519/EdDSA, rotating JWKS keys
    # (FD-14, docs/03 §11 §7, §13). The signing seed is a 32-byte Ed25519 seed as hex; the Identity
    # node holds it and issues tokens, resource servers hold only the derived public key. Empty in
    # dev (HS256 path). ``TALEEM_JWT_VERIFICATION_KEYS`` = extra "kid:hexpub,.." public keys held
    # during a rotation overlap. iss/aud bind tokens to this issuer + audience.
    jwt_signing_seed_hex: str = field(
        default_factory=lambda: _get_secret("TALEEM_JWT_SIGNING_SEED", ""), repr=False
    )
    jwt_signing_kid: str = field(
        default_factory=lambda: _get("TALEEM_JWT_SIGNING_KID", DEFAULT_JWT_SIGNING_KID)
    )
    jwt_verification_keys_csv: str = field(
        default_factory=lambda: _get("TALEEM_JWT_VERIFICATION_KEYS", "")
    )
    # Signer port backend (FD-14): "env" signs with TALEEM_JWT_SIGNING_SEED held in memory
    # (development, test, synthetic pilot); "aws-kms" / "gcp-kms" sign inside that KMS through the
    # adapters in auth/kms_providers.py (key reference = key ARN / CryptoKeyVersion name; public key
    # read from the KMS at startup and, if TALEEM_KMS_TOKEN_PUBLIC_KEY is set, pinned to it);
    # "kms" is the generic port for an injected remote signer and fails closed without one. Which
    # KMS production uses is the open FD-14 / FD-02 decision.
    signer_backend: str = field(default_factory=lambda: _get("TALEEM_SIGNER_BACKEND", "env"))
    kms_token_key_ref: str = field(default_factory=lambda: _get("TALEEM_KMS_TOKEN_KEY_REF", ""))
    kms_token_public_key_hex: str = field(
        default_factory=lambda: _get("TALEEM_KMS_TOKEN_PUBLIC_KEY", "")
    )
    # Rotation overlap for KMS-held keys: "[kid=]key_ref,..." of previous signing keys whose public
    # halves stay in the JWKS (and verify) until their last token expires. A kid left out is the
    # key's RFC 7638 thumbprint — the same default the active KMS key uses.
    kms_token_previous_key_refs: str = field(
        default_factory=lambda: _get("TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS", "")
    )
    # Region for the AWS KMS client (blank => the SDK's default chain). Google Cloud KMS takes its
    # location from the key name. Credentials are never settings: the host's workload identity.
    kms_region: str = field(default_factory=lambda: _get("TALEEM_KMS_REGION", ""))
    jwt_issuer: str = field(default_factory=lambda: _get("TALEEM_JWT_ISSUER", "taleem-identity"))
    jwt_audience: str = field(
        default_factory=lambda: _get("TALEEM_JWT_AUDIENCE", "taleem-core-api")
    )
    # Envelope encryption of sensitive learner fields (auth/envelope.py, alembic 0035). The KEK
    # wraps per-subject data keys. "local" holds a 32-byte AES-256 KEK (hex) from TALEEM_DATA_KEK /
    # TALEEM_DATA_KEK_FILE in process memory; unset outside production => a fixed, well-known
    # DEVELOPMENT KEK (kid dev-data-kek-1). Production refuses the development KEK and any dev- kid
    # (_assert_production_safe). "kms" is the generic port for an injected KEK provider and fails
    # closed without one. Which KMS holds the production KEK is the open FD-14 decision.
    data_kek_backend: str = field(default_factory=lambda: _get("TALEEM_DATA_KEK_BACKEND", "local"))
    data_kek_hex: str = field(
        default_factory=lambda: _get_secret("TALEEM_DATA_KEK", ""), repr=False
    )
    data_kek_id: str = field(default_factory=lambda: _get("TALEEM_DATA_KEK_ID", ""))
    # Database URL for the SQL persistence adapters. Empty => in-memory SQLite (governance-safe
    # local/dev default). Production MUST set a real PostgreSQL URL (enforced in load_settings).
    database_url: str = field(
        default_factory=lambda: _get_secret("TALEEM_DATABASE_URL", ""), repr=False
    )
    request_timeout_ms: int = field(
        default_factory=lambda: _get_int("TALEEM_REQUEST_TIMEOUT_MS", 30000)
    )
    # Offline package signing (Phase 6.2C-1): a 32-byte Ed25519 seed as hex. DEV DEFAULT ONLY —
    # a fixed, well-known seed for local/dev; production MUST supply a real seed (ideally KMS-held,
    # FD-14) via env. The private seed never leaves the server; clients hold only the public key.
    offline_signing_seed_hex: str = field(
        default_factory=lambda: _get_secret(
            "TALEEM_OFFLINE_SIGNING_SEED", DEFAULT_OFFLINE_SIGNING_SEED
        ),
        repr=False,
    )
    offline_signing_key_id: str = field(
        default_factory=lambda: _get("TALEEM_OFFLINE_SIGNING_KEY_ID", "dev-ed25519-1")
    )
    # Academic-record signing (ACADEMIC_RECORDS_CONTRACT): a 32-byte Ed25519 seed as hex, signed
    # through the platform Signer port. Empty => a fixed DEVELOPMENT seed outside production (its
    # documents say ``development_key: true``) and NO signer in production (issuing is refused,
    # 503). A KMS-held key (FD-14) is a release condition. ``TALEEM_RECORDS_VERIFICATION_KEYS`` =
    # retired "kid:hexpub,.." public keys, so documents signed before a rotation still verify.
    records_signing_seed_hex: str = field(
        default_factory=lambda: _get("TALEEM_RECORDS_SIGNING_SEED", "")
    )
    records_signing_kid: str = field(
        default_factory=lambda: _get("TALEEM_RECORDS_SIGNING_KID", "taleem-records-ed25519-1")
    )
    records_verification_keys_csv: str = field(
        default_factory=lambda: _get("TALEEM_RECORDS_VERIFICATION_KEYS", "")
    )
    # Browser SPAs are served from a different origin than the API (e.g. app.taleem.dev vs
    # api.taleem.dev), so cross-origin requests need an explicit CORS allowlist. CSV of exact
    # origins; empty => same-origin only (no CORS headers). Never "*" — the API is credentialed.
    cors_allowed_origins_csv: str = field(
        default_factory=lambda: _get("TALEEM_CORS_ALLOWED_ORIGINS", "")
    )
    # Work factor for guardian passphrase and child PIN hashing (identity context). Exposed so the
    # test suite can run hundreds of sign-ins without spending minutes on PBKDF2; production is
    # protected by ``_assert_production_safe``, which refuses to boot below the OWASP minimum, so a
    # stray environment variable cannot weaken a real deployment.
    kdf_iterations: int = field(
        default_factory=lambda: _get_int("TALEEM_KDF_ITERATIONS", MIN_KDF_ITERATIONS)
    )
    # DEV/DEMO SEED ONLY: static guardian→children links layered under the identity context's real
    # links (enrolled learners with live consent). Ignored in production, where only consent links.
    # Format: "guardianRef=Name:childA,childB;guardianRef2:childC".
    guardian_links_csv: str = field(default_factory=lambda: _get("TALEEM_GUARDIAN_LINKS", ""))
    # Header a trusted edge overwrites with the real client address, used to key the public identity
    # routes' rate limit. Without it every request behind a proxy shares one budget. Defaults to
    # ``x-real-ip`` on Vercel (``VERCEL=1``), which sets that header itself and does not pass a
    # client-supplied value through; empty elsewhere (the socket peer is used).
    client_ip_header: str = field(
        default_factory=lambda: _get(
            "TALEEM_CLIENT_IP_HEADER", "x-real-ip" if os.environ.get("VERCEL") == "1" else ""
        )
    )
    # AI Teacher generative tier provider slot (Phase D). "" => no generative tier at all;
    # "stub" => the deterministic offline stub (dev/test only, refused in production);
    # "anthropic" => the FD-03 Claude adapter (ports/llm_anthropic.py), built ONLY when every FD-03
    # approval setting below is present (production refuses to boot on a partial set; elsewhere the
    # app stays on the deterministic engine); any other value names a provider but is inert.
    # The tier itself is off unless the `ai_teacher.generative_rephrase` flag is enabled.
    ai_provider: str = field(default_factory=lambda: _get("TALEEM_AI_PROVIDER", ""))
    # FD-03 approval settings for TALEEM_AI_PROVIDER=anthropic. Unset in every environment until the
    # founder records the six FD-03 approvals (docs/decisions/FD-03-ai-provider-residency.md).
    # A dedicated key variable: the SDK's ANTHROPIC_API_KEY / profile discovery is never used.
    ai_anthropic_api_key: str = field(
        default_factory=lambda: _get_secret("TALEEM_AI_ANTHROPIC_API_KEY", ""), repr=False
    )
    ai_inference_geo: str = field(default_factory=lambda: _get("TALEEM_AI_INFERENCE_GEO", ""))
    ai_zdr_confirmed: str = field(default_factory=lambda: _get("TALEEM_AI_ZDR_CONFIRMED", ""))
    ai_fd03_approval_ref: str = field(
        default_factory=lambda: _get("TALEEM_AI_FD03_APPROVAL_REF", "")
    )
    ai_timeout_seconds: float = field(
        default_factory=lambda: float(_get_int("TALEEM_AI_TIMEOUT_SECONDS", 15))
    )
    # Per-learner, per-UTC-day inference quota for the generative tier (free-tier sustainability).
    # Exhaustion serves the templated authored engine — never an error. Real values await FD-07.
    ai_learner_daily_calls: int = field(
        default_factory=lambda: _get_int("TALEEM_AI_LEARNER_DAILY_CALLS", 20)
    )
    ai_learner_daily_tokens: int = field(
        default_factory=lambda: _get_int("TALEEM_AI_LEARNER_DAILY_TOKENS", 20_000)
    )
    # Per-learner, per-UTC-day cost cap in micro-USD (the FD-07 envelope). 0 => no cost cap; a real
    # provider in production requires a positive value.
    ai_learner_daily_cost_micros: int = field(
        default_factory=lambda: _get_int("TALEEM_AI_LEARNER_DAILY_COST_MICROS", 0)
    )
    # Platform-wide cost cap in micro-USD per UTC day, over every learner, read from the shared
    # usage ledger before each generative call (FD-03 §9.6). Reaching it serves the authored engine
    # to everyone until the next UTC day. 0 => no platform cap; a real provider in production
    # requires a positive value. Alert at 80% (infra/monitoring/alerts.yml).
    ai_platform_daily_cost_micros: int = field(
        default_factory=lambda: _get_int("TALEEM_AI_PLATFORM_DAILY_COST_MICROS", 0)
    )
    # Tutoring turns one practice item may get in a row before the deterministic authored path
    # (worked example + mentor flag) takes over; clamped to 1..8 by the service (fail closed).
    ai_tutoring_max_turns: int = field(
        default_factory=lambda: _get_int("TALEEM_AI_TUTORING_MAX_TURNS", 3)
    )
    # Human transcript review of AI Teacher evaluation runs (AI_TEACHER_EVALUATION.md §9): how many
    # reviewers must review each transcript before it has an outcome (the two-reviewer rule). An
    # import may set its own value (1–5); out-of-range values are refused at startup.
    ai_transcript_reviews_required: int = field(
        default_factory=lambda: _get_int("TALEEM_AI_TRANSCRIPT_REVIEWS_REQUIRED", 2)
    )
    # Safeguarding "acknowledge within" thresholds, JSON {"T1": seconds, ...}. UNSET by default and
    # deliberately so: the SLA is an owner decision (FD-06); no number is invented here.
    safeguarding_ack_sla_json: str = field(
        default_factory=lambda: _get("TALEEM_SAFEGUARDING_ACK_SLA_SECONDS", "")
    )

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION

    @property
    def has_asymmetric_signing(self) -> bool:
        return bool(self.jwt_signing_seed_hex.strip())

    def enabled_flags(self) -> frozenset[str]:
        return frozenset(f.strip() for f in self.enabled_flags_csv.split(",") if f.strip())

    def cors_allowed_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins_csv.split(",") if o.strip()]


# OWASP Password Storage Cheat Sheet (2023) for PBKDF2-HMAC-SHA256. Production may raise this but
# never lower it.
MIN_KDF_ITERATIONS = 600_000

DEFAULT_JWT_DEV_SECRET = "dev-only-not-secret"  # noqa: S105 (sentinel default, rejected in prod)
# A fixed dev Ed25519 seed (bytes 00..1f as hex). Dev/local only — rejected in production.
DEFAULT_OFFLINE_SIGNING_SEED = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"


KMS_PROVIDER_BACKENDS = ("aws-kms", "gcp-kms")

# Secret values that exist in this repository (compose files, examples, tests) or are the usual
# placeholder words. A production secret equal to one of them is not a secret. Compared
# case-insensitively.
KNOWN_PLAINTEXT_DEFAULTS: frozenset[str] = frozenset(
    {
        DEFAULT_JWT_DEV_SECRET,
        "local-dev-only",  # docker-compose.yml PostgreSQL password
        "changeme",
        "change-me",
        "password",
        "postgres",
        "secret",
        "example",
        "test",
    }
)


class InsecureConfigurationError(RuntimeError):
    """Raised when production would boot with an insecure default (fail closed)."""


def _plaintext_default_problems(settings: Settings) -> list[str]:
    """Production refuses secrets that are repository defaults or placeholders, and a database
    connection that explicitly disables TLS."""
    problems: list[str] = []
    try:
        parts = urlsplit(settings.database_url.strip())
        password = parts.password or ""
        query = parse_qs(parts.query)
    except ValueError:
        password, query = "", {}
    if password and password.lower() in KNOWN_PLAINTEXT_DEFAULTS:
        problems.append(
            "TALEEM_DATABASE_URL uses a development/placeholder password (inject the real one "
            "from the platform secret store, e.g. TALEEM_DATABASE_URL_FILE)"
        )
    if any(mode.lower() in {"disable", "allow"} for mode in query.get("sslmode", [])):
        problems.append(
            "TALEEM_DATABASE_URL sets sslmode=disable/allow (plaintext database traffic)"
        )
    api_key = settings.ai_anthropic_api_key.strip()
    if api_key and api_key.lower() in KNOWN_PLAINTEXT_DEFAULTS:
        problems.append("TALEEM_AI_ANTHROPIC_API_KEY is a placeholder value")
    for origin in settings.cors_allowed_origins():
        if "*" in origin or not origin.startswith("https://"):
            problems.append(
                f"TALEEM_CORS_ALLOWED_ORIGINS entry {origin!r} is not an exact https:// origin"
            )
    return problems


def _data_kek_problems(settings: Settings) -> list[str]:
    """The data KEK in production (auth/envelope.py): the development KEK is refused exactly as the
    development signing seeds are, and the KEK must be a key of its own (key separation)."""
    from ..auth.envelope import (
        KEK_BACKEND_KMS,
        KEK_BACKEND_LOCAL,
        is_development_kek,
        normalise_kek_backend,
    )

    backend = normalise_kek_backend(settings.data_kek_backend)
    if backend == KEK_BACKEND_KMS:
        return []  # the KEK never leaves the KMS; create_app fails closed without a provider
    if backend != KEK_BACKEND_LOCAL:
        return [f"TALEEM_DATA_KEK_BACKEND={settings.data_kek_backend!r} is not a known backend"]
    if is_development_kek(settings.data_kek_hex, settings.data_kek_id):
        return [
            "TALEEM_DATA_KEK is unset, is the well-known development KEK, or TALEEM_DATA_KEK_ID "
            "is a dev- id (learner data would be encrypted under a published key)"
        ]
    kek = settings.data_kek_hex.strip().lower()
    try:
        raw = bytes.fromhex(kek)
    except ValueError:
        raw = b""
    if len(raw) != 32:
        return ["TALEEM_DATA_KEK must be a 32-byte hex AES-256 key"]
    seeds = {
        settings.jwt_signing_seed_hex.strip().lower(),
        settings.offline_signing_seed_hex.strip().lower(),
        settings.records_signing_seed_hex.strip().lower(),
    }
    if kek in seeds:
        return ["TALEEM_DATA_KEK must differ from every signing seed (key separation)"]
    return []


def _assert_production_safe(settings: Settings) -> None:
    """Fail closed on insecure production defaults (CTO H8)."""
    if not settings.is_production:
        return
    problems: list[str] = []
    # Production is asymmetric-only (FD-14): require a real Ed25519 signing seed; the HS256 dev path
    # is not used in production, so a lingering default dev secret is not itself the gate.
    backend = settings.signer_backend.strip().lower().replace("_", "-") or "env"
    if backend == "kms":
        # The key never leaves the KMS, so there is no seed to check. Startup still fails closed in
        # build_auth_context unless a remote signer is injected.
        if not settings.kms_token_key_ref.strip() or not settings.kms_token_public_key_hex.strip():
            problems.append(
                "TALEEM_SIGNER_BACKEND=kms needs TALEEM_KMS_TOKEN_KEY_REF and "
                "TALEEM_KMS_TOKEN_PUBLIC_KEY"
            )
        if settings.has_asymmetric_signing:
            problems.append(
                "TALEEM_JWT_SIGNING_SEED must be unset when tokens are signed by a KMS key"
            )
    elif backend in KMS_PROVIDER_BACKENDS:
        # The public key is read from the KMS at startup (auth/kms_providers.py); a key that cannot
        # be read, or that has the wrong type, stops the boot there.
        if not settings.kms_token_key_ref.strip():
            problems.append(f"TALEEM_SIGNER_BACKEND={backend} needs TALEEM_KMS_TOKEN_KEY_REF")
        if settings.has_asymmetric_signing:
            problems.append(
                "TALEEM_JWT_SIGNING_SEED must be unset when tokens are signed by a KMS key"
            )
        pin = settings.kms_token_public_key_hex.strip()
        if pin:
            try:
                pin_len = len(bytes.fromhex(pin))
            except ValueError:
                pin_len = 0
            if pin_len not in (32, 65):
                problems.append(
                    "TALEEM_KMS_TOKEN_PUBLIC_KEY must be a hex Ed25519 (32-byte) or P-256 "
                    "(65-byte uncompressed) public key"
                )
    elif backend != "env":
        problems.append(f"TALEEM_SIGNER_BACKEND={settings.signer_backend!r} is not a known backend")
    elif not settings.has_asymmetric_signing:
        problems.append(
            "TALEEM_JWT_SIGNING_SEED is unset (production signs tokens asymmetrically, not HS256)"
        )
    else:
        seed = settings.jwt_signing_seed_hex.strip()
        try:
            raw = bytes.fromhex(seed)
        except ValueError:
            raw = b""
        if len(raw) != 32:
            problems.append("TALEEM_JWT_SIGNING_SEED must be a 32-byte hex Ed25519 seed")
        elif seed.lower() == DEFAULT_OFFLINE_SIGNING_SEED:
            problems.append("TALEEM_JWT_SIGNING_SEED is the well-known development seed")
        elif seed == settings.offline_signing_seed_hex.strip():
            problems.append(
                "TALEEM_JWT_SIGNING_SEED must differ from the offline-signing seed (key separation)"
            )
    if not settings.database_url.strip():
        problems.append(
            "TALEEM_DATABASE_URL is unset (production must use PostgreSQL, not in-memory)"
        )
    problems.extend(_plaintext_default_problems(settings))
    if settings.kdf_iterations < MIN_KDF_ITERATIONS:
        problems.append(
            f"TALEEM_KDF_ITERATIONS is {settings.kdf_iterations}, below the minimum "
            f"{MIN_KDF_ITERATIONS} (guardian passphrases and child PINs would hash too cheaply)"
        )
    if settings.offline_signing_seed_hex == DEFAULT_OFFLINE_SIGNING_SEED:
        problems.append("TALEEM_OFFLINE_SIGNING_SEED is the built-in default (forgeable packages)")
    problems.extend(_data_kek_problems(settings))
    if settings.ai_provider.strip().lower() == "stub":
        problems.append("TALEEM_AI_PROVIDER=stub (a scripted test gateway; never for children)")
    if settings.ai_provider.strip().lower() == "anthropic":
        # FD-03: a real provider in production needs every approval setting — never a partial set.
        from ..ports.llm_anthropic import settings_problems

        problems.extend(f"TALEEM_AI_PROVIDER=anthropic: {p}" for p in settings_problems(settings))
        if settings.ai_learner_daily_cost_micros <= 0:
            problems.append(
                "TALEEM_AI_PROVIDER=anthropic: TALEEM_AI_LEARNER_DAILY_COST_MICROS is unset "
                "(the FD-07 per-learner cost envelope)"
            )
        if settings.ai_platform_daily_cost_micros <= 0:
            problems.append(
                "TALEEM_AI_PROVIDER=anthropic: TALEEM_AI_PLATFORM_DAILY_COST_MICROS is unset "
                "(the platform-wide daily spend cap, FD-03 §9.6)"
            )
    if problems:
        raise InsecureConfigurationError(
            "refusing to start in production with insecure defaults: " + "; ".join(problems)
        )


def load_settings() -> Settings:
    """Build settings from the environment (fails closed on insecure production defaults)."""
    settings = Settings()
    _assert_production_safe(settings)
    return settings
