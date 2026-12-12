"""KMS provider adapters for the signer port (FD-14): AWS KMS and Google Cloud KMS.

Neither adapter chooses a provider. ``TALEEM_SIGNER_BACKEND`` does, once the founder decides FD-14
and FD-02; until then both sit unused. Each adapter wraps an SDK *client object* through a narrow
structural type, so:

- the SDK (``boto3`` / ``google-cloud-kms``) is imported only when its backend is selected, and is
  not a dependency of this package (install the ``aws-kms`` or ``gcp-kms`` extra on the host);
- the tests drive the adapters with in-memory fake clients and make no cloud calls.

Supported key types (asymmetric signing keys only; the private key never leaves the KMS):

========================  ==================================  ===================  ========
Provider                  Key spec / algorithm                What is sent         JWS alg
========================  ==================================  ===================  ========
AWS KMS                   ``ECC_NIST_P256`` / ``ECDSA_SHA_256``  SHA-256 digest      ES256
AWS KMS                   ``ECC_NIST_EDWARDS25519`` /         the message (RAW)    EdDSA
                          ``ED25519_SHA_512``
Google Cloud KMS          ``EC_SIGN_P256_SHA256``             SHA-256 digest       ES256
Google Cloud KMS          ``EC_SIGN_ED25519``                 the message (data)   EdDSA
========================  ==================================  ===================  ========

Ed25519 availability differs by provider, region and protection level; confirm it at decision time
(FD-14 brief). P-256 is available everywhere, and the verifier accepts it.

The KMS returns ECDSA signatures in DER; they are converted to the JWS ``r || s`` form here, and the
``KmsSigner`` then verifies every signature locally against the public key before it is used.
"""

from __future__ import annotations

import hashlib
import importlib
import re
from collections.abc import Mapping
from typing import Any, Protocol

from .key_encoding import (
    ALG_EDDSA,
    ALG_ES256,
    KeyEncodingError,
    der_from_pem,
    ecdsa_der_to_raw,
    public_key_from_spki,
)
from .signer import (
    BACKEND_AWS_KMS,
    BACKEND_GCP_KMS,
    KmsProvider,
    ProviderKey,
    SignerConfigurationError,
    SignerError,
)

# ---------------------------------------------------------------------------------------- AWS KMS

_AWS_SPECS: dict[str, str] = {"ECC_NIST_P256": ALG_ES256, "ECC_NIST_EDWARDS25519": ALG_EDDSA}
_AWS_SIGNING: dict[str, tuple[str, str]] = {
    # alg -> (SigningAlgorithm, MessageType)
    ALG_ES256: ("ECDSA_SHA_256", "DIGEST"),
    ALG_EDDSA: ("ED25519_SHA_512", "RAW"),
}


class AwsKmsClient(Protocol):
    """The two ``boto3`` KMS client operations the adapter uses (keyword-only, as boto3 does)."""

    def get_public_key(self, **kwargs: Any) -> Mapping[str, Any]: ...

    def sign(self, **kwargs: Any) -> Mapping[str, Any]: ...


class AwsKmsProvider:
    """AWS KMS asymmetric signing (``kms:Sign`` + ``kms:GetPublicKey`` on the key only).

    ``key_ref`` should be a key ARN, not an alias: an alias re-pointed to a new key would change the
    signing key under a running process. (It would fail closed, because every signature is checked
    against the public key read at startup, but rotation should be an explicit restart.)
    """

    name = BACKEND_AWS_KMS

    def __init__(self, client: AwsKmsClient) -> None:
        self._client = client

    def public_key(self, key_ref: str) -> ProviderKey:
        response = self._client.get_public_key(KeyId=key_ref)
        usage = response.get("KeyUsage")
        if usage != "SIGN_VERIFY":
            raise SignerConfigurationError(f"key usage is {usage!r}, not SIGN_VERIFY")
        spec = str(response.get("KeySpec") or response.get("CustomerMasterKeySpec") or "")
        expected = _AWS_SPECS.get(spec)
        if expected is None:
            raise SignerConfigurationError(
                f"key spec {spec!r} is not supported (use ECC_NIST_P256 or ECC_NIST_EDWARDS25519)"
            )
        der = response.get("PublicKey")
        if not isinstance(der, bytes | bytearray):
            raise SignerConfigurationError("GetPublicKey returned no DER public key")
        alg, raw = public_key_from_spki(bytes(der))
        if alg != expected:
            raise SignerConfigurationError(f"key spec {spec} does not match its public key")
        signing_algorithm = _AWS_SIGNING[alg][0]
        offered = response.get("SigningAlgorithms")
        if offered is not None and signing_algorithm not in offered:
            raise SignerConfigurationError(f"key does not offer {signing_algorithm}")
        return ProviderKey(alg, raw)

    def sign(self, key_ref: str, message: bytes, algorithm: str) -> bytes:
        signing_algorithm, message_type = _AWS_SIGNING[algorithm]
        payload = hashlib.sha256(message).digest() if message_type == "DIGEST" else message
        response = self._client.sign(
            KeyId=key_ref,
            Message=payload,
            MessageType=message_type,
            SigningAlgorithm=signing_algorithm,
        )
        signature = response.get("Signature")
        if not isinstance(signature, bytes | bytearray):
            raise SignerError("AWS KMS returned no signature")
        return _to_jws_signature(bytes(signature), algorithm)


# ------------------------------------------------------------------------------- Google Cloud KMS

_GCP_ALGORITHMS: dict[str, str] = {"EC_SIGN_P256_SHA256": ALG_ES256, "EC_SIGN_ED25519": ALG_EDDSA}
# A CryptoKeyVersion resource name: signing always targets one immutable key version.
_GCP_VERSION_NAME = re.compile(
    r"^projects/[^/]+/locations/[^/]+/keyRings/[^/]+/cryptoKeys/[^/]+/cryptoKeyVersions/[^/]+$"
)


class GcpKmsClient(Protocol):
    """The two ``google.cloud.kms.KeyManagementServiceClient`` operations the adapter uses."""

    def get_public_key(self, *, request: Mapping[str, Any]) -> Any: ...

    def asymmetric_sign(self, *, request: Mapping[str, Any]) -> Any: ...


def _enum_name(value: Any) -> str:
    """A proto enum's name (``CryptoKeyVersionAlgorithm.EC_SIGN_P256_SHA256`` -> the name)."""
    name = getattr(value, "name", None)
    return str(name if name is not None else value).rsplit(".", 1)[-1]


class GcpKmsProvider:
    """Google Cloud KMS asymmetric signing (``cloudkms.cryptoKeyVersions.useToSign`` and
    ``viewPublicKey`` on the key only). ``key_ref`` is a full CryptoKeyVersion resource name."""

    name = BACKEND_GCP_KMS

    def __init__(self, client: GcpKmsClient) -> None:
        self._client = client

    @staticmethod
    def _check_name(key_ref: str) -> None:
        if not _GCP_VERSION_NAME.match(key_ref):
            raise SignerConfigurationError(
                "the key reference must be a CryptoKeyVersion name "
                "(projects/…/locations/…/keyRings/…/cryptoKeys/…/cryptoKeyVersions/N)"
            )

    def public_key(self, key_ref: str) -> ProviderKey:
        self._check_name(key_ref)
        response = self._client.get_public_key(request={"name": key_ref})
        returned_name = getattr(response, "name", "") or key_ref
        if returned_name != key_ref:
            raise SignerConfigurationError("GetPublicKey answered for a different key version")
        algorithm = _enum_name(getattr(response, "algorithm", ""))
        expected = _GCP_ALGORITHMS.get(algorithm)
        if expected is None:
            raise SignerConfigurationError(
                f"algorithm {algorithm!r} is not supported "
                "(use EC_SIGN_P256_SHA256 or EC_SIGN_ED25519)"
            )
        try:
            alg, raw = public_key_from_spki(der_from_pem(str(getattr(response, "pem", ""))))
        except KeyEncodingError as exc:
            raise SignerConfigurationError(str(exc)) from None
        if alg != expected:
            raise SignerConfigurationError(f"algorithm {algorithm} does not match its public key")
        return ProviderKey(alg, raw)

    def sign(self, key_ref: str, message: bytes, algorithm: str) -> bytes:
        self._check_name(key_ref)
        request: dict[str, Any] = {"name": key_ref}
        if algorithm == ALG_ES256:
            request["digest"] = {"sha256": hashlib.sha256(message).digest()}
        else:
            request["data"] = message
        response = self._client.asymmetric_sign(request=request)
        returned_name = getattr(response, "name", "") or key_ref
        if returned_name != key_ref:
            raise SignerError("Cloud KMS signed with a different key version")
        signature = getattr(response, "signature", None)
        if not isinstance(signature, bytes | bytearray):
            raise SignerError("Cloud KMS returned no signature")
        return _to_jws_signature(bytes(signature), algorithm)


# ---------------------------------------------------------------------------------------- shared


def _to_jws_signature(signature: bytes, algorithm: str) -> bytes:
    if algorithm == ALG_ES256:
        try:
            return ecdsa_der_to_raw(signature)
        except KeyEncodingError as exc:
            raise SignerError(f"malformed ECDSA signature from the KMS: {exc}") from None
    return signature


def _import(module: str, extra: str) -> Any:
    try:
        return importlib.import_module(module)
    except ImportError:
        raise SignerConfigurationError(
            f"the {module!r} package is not installed; install the core-api '{extra}' extra on "
            "this host (pip install 'taleem-core[" + extra + "]')"
        ) from None


def default_provider(backend: str, *, region: str = "") -> KmsProvider:
    """The real provider for ``backend``, built from the host's ambient credentials.

    Credentials are never read from Taleem settings: AWS uses its default chain (instance / task
    role, web identity, environment), Google uses Application Default Credentials (attached service
    account or workload identity). See ``docs/03-security-privacy/SECRETS_AND_SIGNING_KEYS.md``.
    """
    if backend == BACKEND_AWS_KMS:
        boto3 = _import("boto3", "aws-kms")
        client = boto3.client("kms", region_name=region.strip() or None)
        return AwsKmsProvider(client)
    if backend == BACKEND_GCP_KMS:
        kms = _import("google.cloud.kms", "gcp-kms")
        return GcpKmsProvider(kms.KeyManagementServiceClient())
    raise SignerConfigurationError(f"no KMS provider adapter for backend {backend!r}")
