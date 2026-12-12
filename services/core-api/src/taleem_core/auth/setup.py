"""Compose the runtime auth context from settings (keys → verifier).

Production wires an **asymmetric, JWKS-verifying** ``TokenVerifier`` (EdDSA, or ES256 for a
KMS-held P-256 key); dev/local wires the HS256 path (and EdDSA too, if a signing seed is configured,
so EdDSA can be exercised locally). The issuer/audience binding is enforced in production and left
lenient in dev so the existing HS256 test tokens (which omit iss/aud) keep verifying.

Signing-key backends (``TALEEM_SIGNER_BACKEND``): ``env`` (in-memory seed), ``aws-kms`` /
``gcp-kms`` (the provider adapters in ``kms_providers``), and the generic ``kms`` port for an
injected remote signer. The JWKS publishes the active key plus every rotation-overlap key: public
keys from ``TALEEM_JWT_VERIFICATION_KEYS`` and, for a KMS backend, the previous KMS keys named in
``TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS``.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..platform.config import DEFAULT_JWT_SIGNING_KID, Settings
from .jwt_verifier import TokenVerifier
from .keys import KeySet, VerifyKey, parse_verify_keys
from .signer import (
    PROVIDER_BACKENDS,
    KmsProvider,
    RemoteSign,
    Signer,
    SignerConfigurationError,
    build_token_signer,
    normalise_backend,
    provider_verify_keys,
    verify_key_from_jwk,
)


@dataclass(frozen=True)
class AuthContext:
    verifier: TokenVerifier
    keyset: KeySet
    signer: Signer | None  # present iff this node can issue (sign) tokens


def build_auth_context(
    settings: Settings,
    *,
    remote_sign: RemoteSign | None = None,
    kms_provider: KmsProvider | None = None,
) -> AuthContext:
    """``remote_sign`` feeds the generic ``kms`` backend; ``kms_provider`` overrides the real
    provider adapter for ``aws-kms`` / ``gcp-kms`` (tests pass a fake client through it)."""
    backend = normalise_backend(settings.signer_backend)
    provider = kms_provider
    if provider is None and backend in PROVIDER_BACKENDS:
        from .kms_providers import default_provider

        provider = default_provider(backend, region=settings.kms_region)
    # A KMS key left on the development default kid is published under its RFC 7638 thumbprint.
    default_kid = DEFAULT_JWT_SIGNING_KID

    verify_keys: list[VerifyKey] = []
    signer = build_token_signer(
        backend=settings.signer_backend,
        kid=settings.jwt_signing_kid,
        seed_hex=settings.jwt_signing_seed_hex,
        kms_key_ref=settings.kms_token_key_ref,
        kms_public_key_hex=settings.kms_token_public_key_hex,
        remote_sign=remote_sign,
        kms_provider=provider,
        default_kid=default_kid,
    )
    if signer is not None:
        verify_keys.append(verify_key_from_jwk(signer.public_jwk()))
    # Extra public keys held during a rotation overlap. The active signer's kid wins a collision.
    overlap: list[VerifyKey] = list(parse_verify_keys(settings.jwt_verification_keys_csv))
    if settings.kms_token_previous_key_refs.strip():
        if provider is None or backend not in PROVIDER_BACKENDS:
            raise SignerConfigurationError(
                "TALEEM_KMS_TOKEN_PREVIOUS_KEY_REFS needs TALEEM_SIGNER_BACKEND=aws-kms or gcp-kms"
            )
        overlap.extend(
            provider_verify_keys(
                provider, settings.kms_token_previous_key_refs, default_kid=default_kid
            )
        )
    seen = {k.kid for k in verify_keys}
    for key in overlap:
        if key.kid not in seen:
            verify_keys.append(key)
            seen.add(key.kid)
    keyset = KeySet(tuple(verify_keys))

    if settings.is_production:
        # Asymmetric only. Bind tokens to this issuer + audience.
        verifier = TokenVerifier(
            keyset=keyset,
            hs256_secret=None,
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            allow_hs256=False,
        )
    else:
        # Dev/local: HS256 (back-compat) + asymmetric when a signing key is present. Lenient iss/aud
        # so existing HS256 test tokens (no iss/aud) keep verifying.
        verifier = TokenVerifier(
            keyset=keyset if verify_keys else None,
            hs256_secret=settings.jwt_dev_secret,
            issuer=None,
            audience=None,
            allow_hs256=True,
        )
    return AuthContext(verifier=verifier, keyset=keyset, signer=signer)
