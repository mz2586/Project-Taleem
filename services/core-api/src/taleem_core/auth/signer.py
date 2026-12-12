"""The signer port (FD-14): callers get signatures over bytes and never touch key material.

Everything that signs — access-token issuance (``identity/application/tokens.py``) and offline
lesson packages (``learning/adapters/package_signer.py``) — depends on ``Signer``, not on a seed.
Implementations:

- ``EnvSeedSigner`` — an Ed25519 seed supplied through the environment and held in process memory.
  Byte-identical signatures to the pre-port code (pinned by a golden test). Development, test, and
  the synthetic pilot only, per the FD-14 brief.
- ``KmsSigner`` — a key that never leaves a KMS/HSM, reached through a ``remote_sign`` callable.
  Every returned signature is checked against the key's public half before it is used.

Provider adapters (``auth/kms_providers.py``) implement ``KmsProvider`` for AWS KMS and Google
Cloud KMS. They are selected by ``TALEEM_SIGNER_BACKEND=aws-kms|gcp-kms``; the SDK is imported only
when one is selected, and the tests drive them with fake clients. Which provider production uses is
still the open FD-14 / FD-02 decision: the adapters exist so that decision is configuration, not
code. The generic ``kms`` backend remains for an injected ``remote_sign`` (tests, other providers).

Algorithms: ``EdDSA`` (Ed25519) everywhere, and ``ES256`` (P-256 ECDSA) for KMS-held keys, since
Ed25519 support varies by KMS provider and protection level. The verifier accepts both, each only
with a key of its own algorithm.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from ..platform import ed25519, p256
from ..platform.metrics import registry
from .key_encoding import ALG_ES256, KeyEncodingError, jwk_thumbprint, public_jwk
from .keys import VerifyKey

ALG_EDDSA = "EdDSA"
SUPPORTED_ALGORITHMS = (ALG_EDDSA, ALG_ES256)

# (provider key reference, message) -> raw 64-byte JWS signature (Ed25519, or ES256 ``r || s``).
# Supplied by a provider adapter (``kms_providers``) or a test fake; never conjured from config.
RemoteSign = Callable[[str, bytes], bytes]


class SignerError(RuntimeError):
    """A signer produced no usable signature (remote failure, or a signature that won't verify)."""


class SignerConfigurationError(ValueError):
    """The configured signer backend cannot be constructed."""


class Signer(Protocol):
    """Signs bytes with a kid-addressed key whose private half the caller never sees."""

    @property
    def kid(self) -> str: ...

    @property
    def algorithm(self) -> str: ...

    def sign(self, message: bytes) -> bytes: ...

    def public_jwk(self) -> dict[str, str]: ...


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def ed25519_jwk(kid: str, public_key: bytes) -> dict[str, str]:
    """A public Ed25519 key as a JWK (RFC 8037 OKP)."""
    return {
        "kty": "OKP",
        "crv": "Ed25519",
        "kid": kid,
        "use": "sig",
        "alg": ALG_EDDSA,
        "x": _b64url(public_key),
    }


def public_key_from_jwk(jwk: dict[str, str]) -> bytes:
    """The raw 32-byte Ed25519 public key in a JWK, validated."""
    if jwk.get("kty") != "OKP" or jwk.get("crv") != "Ed25519":
        raise SignerConfigurationError("only Ed25519 (OKP) public keys are supported")
    x = jwk.get("x", "")
    raw = base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
    if len(raw) != 32:
        raise SignerConfigurationError("Ed25519 public key must be 32 bytes")
    return raw


def verify_key_from_jwk(jwk: dict[str, str]) -> VerifyKey:
    """A ``VerifyKey`` (Ed25519 or P-256) from a public JWK, validated."""
    kid = jwk.get("kid", "")
    if jwk.get("kty") == "EC" and jwk.get("crv") == "P-256":
        raw = b"\x04" + _b64url_decode(jwk.get("x", "")) + _b64url_decode(jwk.get("y", ""))
        try:
            return VerifyKey(kid, raw, ALG_ES256)
        except ValueError as exc:
            raise SignerConfigurationError(str(exc)) from None
    return VerifyKey(kid, public_key_from_jwk(jwk))


class EnvSeedSigner:
    """Ed25519 with an in-memory seed from the environment (dev/test/synthetic pilot)."""

    def __init__(self, kid: str, seed: bytes) -> None:
        if not kid:
            raise SignerConfigurationError("a signer needs a key id")
        if len(seed) != 32:
            raise SignerConfigurationError("Ed25519 seed must be 32 bytes")
        self._kid = kid
        self._seed = seed
        self._public = ed25519.public_key(seed)

    @classmethod
    def from_hex(cls, kid: str, seed_hex: str) -> EnvSeedSigner:
        try:
            seed = bytes.fromhex(seed_hex.strip())
        except ValueError:
            raise SignerConfigurationError("Ed25519 seed must be hex") from None
        return cls(kid, seed)

    @property
    def kid(self) -> str:
        return self._kid

    @property
    def algorithm(self) -> str:
        return ALG_EDDSA

    def sign(self, message: bytes) -> bytes:
        return ed25519.sign(message, self._seed, self._public)

    def public_jwk(self) -> dict[str, str]:
        return ed25519_jwk(self._kid, self._public)


class KmsSigner:
    """A non-exportable remote key, reached through an injected ``remote_sign`` callable.

    The signer is configured with the key's *public* half (published in the JWKS) and checks every
    returned signature against it before handing it out. That costs one local verification per
    signature and turns a misrouted key reference, a rotated-away key, or a provider fault into an
    explicit ``SignerError`` instead of a token every verifier would silently reject.
    """

    def __init__(
        self,
        *,
        kid: str,
        key_ref: str,
        public_key: bytes,
        remote_sign: RemoteSign,
        algorithm: str = ALG_EDDSA,
    ) -> None:
        if algorithm not in SUPPORTED_ALGORITHMS:
            raise SignerConfigurationError(
                f"unsupported signing algorithm {algorithm!r}; the verifier accepts "
                f"{' and '.join(SUPPORTED_ALGORITHMS)} only"
            )
        if not kid or not key_ref:
            raise SignerConfigurationError("a KMS signer needs a key id and a key reference")
        if algorithm == ALG_EDDSA and len(public_key) != 32:
            raise SignerConfigurationError("Ed25519 public key must be 32 bytes")
        if algorithm == ALG_ES256:
            try:
                p256.decode_public_key(public_key)
            except ValueError as exc:
                raise SignerConfigurationError(str(exc)) from None
        self._kid = kid
        self._key_ref = key_ref
        self._public = public_key
        self._algorithm = algorithm
        self._remote_sign = remote_sign

    @property
    def kid(self) -> str:
        return self._kid

    @property
    def algorithm(self) -> str:
        return self._algorithm

    def _verifies(self, signature: bytes, message: bytes) -> bool:
        if self._algorithm == ALG_ES256:
            return p256.verify(signature, message, self._public)
        return ed25519.verify(signature, message, self._public)

    def sign(self, message: bytes) -> bytes:
        # Every failure is counted: ``TaleemTokenSigningFailing`` (infra/monitoring/alerts.yml)
        # pages on any, because a KMS that cannot sign means nobody can sign in.
        try:
            signature = self._remote_sign(self._key_ref, message)
        except Exception as exc:  # noqa: BLE001 — any provider failure is a signing failure
            registry().inc("taleem_signer_errors_total", kind="remote")
            raise SignerError(f"remote signing failed: {type(exc).__name__}") from exc
        if (
            not isinstance(signature, bytes)
            or len(signature) != 64
            or not self._verifies(signature, message)
        ):
            registry().inc("taleem_signer_errors_total", kind="invalid_signature")
            raise SignerError("remote signature does not verify against the configured public key")
        return signature

    def public_jwk(self) -> dict[str, str]:
        return public_jwk(self._kid, self._algorithm, self._public)


# ------------------------------------------------------------------------------ provider adapters

BACKEND_ENV = "env"
BACKEND_KMS = "kms"  # generic: an injected ``remote_sign`` plus a configured public key
BACKEND_AWS_KMS = "aws-kms"
BACKEND_GCP_KMS = "gcp-kms"
PROVIDER_BACKENDS = (BACKEND_AWS_KMS, BACKEND_GCP_KMS)
SIGNER_BACKENDS = (BACKEND_ENV, BACKEND_KMS, *PROVIDER_BACKENDS)


@dataclass(frozen=True)
class ProviderKey:
    """What a KMS reports about one asymmetric signing key version."""

    algorithm: str  # ALG_EDDSA or ALG_ES256
    public_key: bytes  # raw: 32 bytes (Ed25519) or a 65-byte uncompressed P-256 point


class KmsProvider(Protocol):
    """A KMS adapter: reads a key's public half and asks the KMS for signatures. Never exports."""

    @property
    def name(self) -> str: ...

    def public_key(self, key_ref: str) -> ProviderKey: ...

    def sign(self, key_ref: str, message: bytes, algorithm: str) -> bytes: ...


def normalise_backend(backend: str) -> str:
    """``TALEEM_SIGNER_BACKEND`` in canonical form (blank -> env; case and ``_`` tolerated)."""
    return backend.strip().lower().replace("_", "-") or BACKEND_ENV


def provider_kid(configured_kid: str, default_kid: str, key: ProviderKey) -> str:
    """The kid for a provider-held key: the configured one or, when it is blank or still the
    development default, the key's RFC 7638 thumbprint (a new key version gets a new kid)."""
    kid = configured_kid.strip()
    if kid and kid != default_kid:
        return kid
    return jwk_thumbprint(key.algorithm, key.public_key)


def _read_provider_key(provider: KmsProvider, ref: str, what: str) -> ProviderKey:
    try:
        return provider.public_key(ref)
    except (SignerConfigurationError, KeyEncodingError) as exc:
        raise SignerConfigurationError(f"{provider.name}: {exc}") from None
    except Exception as exc:  # noqa: BLE001 — any provider failure at startup fails closed
        raise SignerConfigurationError(
            f"{provider.name}: could not read the public key of {what} ({type(exc).__name__})"
        ) from exc


def build_provider_signer(
    provider: KmsProvider,
    *,
    kid: str,
    key_ref: str,
    expected_public_key_hex: str = "",
    default_kid: str = "",
) -> KmsSigner:
    """A ``KmsSigner`` over a provider-held key. The public key is read from the KMS once, at
    startup; if ``expected_public_key_hex`` is set it must match (a pin against a misrouted key
    reference or a silently replaced key)."""
    ref = key_ref.strip()
    if not ref:
        raise SignerConfigurationError(
            f"TALEEM_SIGNER_BACKEND={provider.name} needs TALEEM_KMS_TOKEN_KEY_REF"
        )
    key = _read_provider_key(provider, ref, "the signing key")
    pin = expected_public_key_hex.strip()
    if pin:
        try:
            pinned = bytes.fromhex(pin)
        except ValueError:
            raise SignerConfigurationError("TALEEM_KMS_TOKEN_PUBLIC_KEY must be hex") from None
        if pinned != key.public_key:
            raise SignerConfigurationError(
                f"{provider.name}: the signing key's public key does not match "
                "TALEEM_KMS_TOKEN_PUBLIC_KEY (wrong key reference, or the key was replaced)"
            )
    algorithm = key.algorithm

    def remote_sign(ref_: str, message: bytes) -> bytes:
        return provider.sign(ref_, message, algorithm)

    return KmsSigner(
        kid=provider_kid(kid, default_kid, key),
        key_ref=ref,
        public_key=key.public_key,
        remote_sign=remote_sign,
        algorithm=algorithm,
    )


def parse_previous_key_refs(refs_csv: str) -> list[tuple[str, str]]:
    """``"[kid=]key_ref,..."`` as ``(kid, key_ref)`` pairs (kid blank when omitted).

    Only an ``=`` before the first ``/`` separates a kid: AWS ARNs and GCP resource names contain
    neither ``=`` nor ``,``, but a kid must not swallow part of a resource path.
    """
    pairs: list[tuple[str, str]] = []
    for item in (part.strip() for part in refs_csv.split(",")):
        if not item:
            continue
        head = item.split("/", 1)[0]
        if "=" in head:
            kid, ref = item.split("=", 1)
            pairs.append((kid.strip(), ref.strip()))
        else:
            pairs.append(("", item))
    return pairs


def provider_verify_keys(
    provider: KmsProvider, refs_csv: str, *, default_kid: str = ""
) -> tuple[VerifyKey, ...]:
    """Public keys of *previous* provider-held signing keys, still published in the JWKS and
    accepted by the verifier during a rotation overlap. Read from the KMS at startup."""
    out: list[VerifyKey] = []
    for kid, ref in parse_previous_key_refs(refs_csv):
        if not ref:
            raise SignerConfigurationError("TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS has an empty entry")
        key = _read_provider_key(provider, ref, f"previous key {ref!r}")
        out.append(VerifyKey(provider_kid(kid, default_kid, key), key.public_key, key.algorithm))
    return tuple(out)


def build_token_signer(
    *,
    backend: str,
    kid: str,
    seed_hex: str = "",
    kms_key_ref: str = "",
    kms_public_key_hex: str = "",
    remote_sign: RemoteSign | None = None,
    kms_provider: KmsProvider | None = None,
    default_kid: str = "",
) -> Signer | None:
    """The token signer for this deployment, or ``None`` when no asymmetric key is configured.

    - ``env``: the in-memory seed (development, test, synthetic pilot).
    - ``kms``: a key reference, its public key, *and* an injected ``remote_sign`` callable. Without
      the callable, startup fails closed rather than falling back to a seed.
    - ``aws-kms`` / ``gcp-kms``: a provider adapter reads the public key from the KMS and signs
      there. It arrives as ``kms_provider``: ``auth.setup`` builds the real one from configuration
      (``kms_providers``), tests pass fakes.
    """
    choice = normalise_backend(backend)
    if choice == BACKEND_ENV:
        return EnvSeedSigner.from_hex(kid, seed_hex) if seed_hex.strip() else None
    if choice in PROVIDER_BACKENDS:
        if kms_provider is None:
            raise SignerConfigurationError(
                f"TALEEM_SIGNER_BACKEND={choice} selected, but no {choice} client is available"
            )
        return build_provider_signer(
            kms_provider,
            kid=kid,
            key_ref=kms_key_ref,
            expected_public_key_hex=kms_public_key_hex,
            default_kid=default_kid,
        )
    if choice == BACKEND_KMS:
        if not kms_key_ref.strip() or not kms_public_key_hex.strip():
            raise SignerConfigurationError(
                "TALEEM_SIGNER_BACKEND=kms needs TALEEM_KMS_TOKEN_KEY_REF and "
                "TALEEM_KMS_TOKEN_PUBLIC_KEY"
            )
        if remote_sign is None:
            raise SignerConfigurationError(
                "TALEEM_SIGNER_BACKEND=kms selected, but no KMS provider is wired "
                "(use aws-kms or gcp-kms, or inject one); refusing to start rather than sign "
                "with a seed"
            )
        try:
            public_key = bytes.fromhex(kms_public_key_hex.strip())
        except ValueError:
            raise SignerConfigurationError("TALEEM_KMS_TOKEN_PUBLIC_KEY must be hex") from None
        return KmsSigner(
            kid=kid,
            key_ref=kms_key_ref.strip(),
            public_key=public_key,
            remote_sign=remote_sign,
            algorithm=ALG_ES256 if len(public_key) == 65 else ALG_EDDSA,
        )
    raise SignerConfigurationError(
        f"unknown TALEEM_SIGNER_BACKEND {backend!r} (expected one of {', '.join(SIGNER_BACKENDS)})"
    )
