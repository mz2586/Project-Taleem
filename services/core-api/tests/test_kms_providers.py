"""KMS-held signing keys (FD-14): ES256 verification, the AWS / Google Cloud KMS adapters, rotation.

No cloud calls: each provider is driven through an in-memory fake *client* that behaves like the
SDK client (same method names and request/response shapes) and keeps its private key to itself,
the way a KMS does. The fakes sign P-256 with a test-only ECDSA routine built on the curve
arithmetic in ``platform.p256``; external correctness is pinned by the RFC 6979 vector and by a
signature produced by WebCrypto (Node.js ``crypto.subtle``).
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.auth import kms_providers
from taleem_core.auth.jwt_verifier import TokenVerifier, sign_eddsa, sign_jws
from taleem_core.auth.key_encoding import (
    ALG_EDDSA,
    ALG_ES256,
    KeyEncodingError,
    der_from_pem,
    ecdsa_der_to_raw,
    ecdsa_raw_to_der,
    jwk_thumbprint,
    pem_from_der,
    public_key_from_spki,
    spki_from_public_key,
)
from taleem_core.auth.keys import KeySet, VerifyKey, parse_verify_keys
from taleem_core.auth.kms_providers import AwsKmsProvider, GcpKmsProvider, default_provider
from taleem_core.auth.setup import build_auth_context
from taleem_core.auth.signer import (
    KmsSigner,
    SignerConfigurationError,
    SignerError,
    build_token_signer,
    parse_previous_key_refs,
    verify_key_from_jwk,
)
from taleem_core.main import create_app
from taleem_core.platform import ed25519, p256
from taleem_core.platform import metrics as metrics_module
from taleem_core.platform.config import (
    Environment,
    InsecureConfigurationError,
    Settings,
    _assert_production_safe,
)
from taleem_core.platform.errors import Problem
from taleem_core.platform.metrics import Registry, registry

# RFC 6979 §A.2.5 (P-256, SHA-256, message "sample") — a published vector, not key material of ours.
RFC6979_X = 0xC9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721
RFC6979_UX = 0x60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6
RFC6979_UY = 0x7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299
RFC6979_R = 0xEFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716
RFC6979_S = 0xF7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8

# Produced by Node.js WebCrypto (crypto.subtle, ECDSA P-256 / SHA-256), private key discarded.
WEBCRYPTO_PUB = bytes.fromhex(
    "046d3aa99ab368105f14022bdecd41945c4037af74d14a3b86c0a9ea86a1a9e124"
    "66a6886023b8079e7f473b3bae8e2100fa4feb429f23a765f492a8ccfbb74b86"
)
WEBCRYPTO_SPKI = (
    bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200") + WEBCRYPTO_PUB
)
WEBCRYPTO_MSG = b"eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiJ4In0"
WEBCRYPTO_SIG = bytes.fromhex(
    "bff325d259ab82502d8c91eec70cf7feeebf55058b6a27a8e4c4b97d37377264"
    "d1f3baf7d101cc910d6e7d431f3c382add0b2378b861165f07a8e6fdc1322079"
)

AWS_ARN = "arn:aws:kms:region-x:000000000000:key/11111111-2222-3333-4444-555555555555"
AWS_ARN_OLD = "arn:aws:kms:region-x:000000000000:key/99999999-2222-3333-4444-555555555555"
GCP_VERSION = "projects/p/locations/l/keyRings/r/cryptoKeys/token/cryptoKeyVersions/2"
GCP_VERSION_OLD = "projects/p/locations/l/keyRings/r/cryptoKeys/token/cryptoKeyVersions/1"


@pytest.fixture(autouse=True)
def _fresh_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(metrics_module, "_REGISTRY", Registry())


# ------------------------------------------------------------------------------ test-only signers


def _es256_sign(d: int, message: bytes, k: int | None = None) -> bytes:
    """Textbook ECDSA (test fakes only — production P-256 keys live in the KMS)."""
    e = int.from_bytes(hashlib.sha256(message).digest(), "big")
    while True:
        nonce = k if k is not None else secrets.randbelow(p256.N - 1) + 1
        point = p256.scalar_mult(nonce)
        assert point is not None
        r = point[0] % p256.N
        s = pow(nonce, -1, p256.N) * (e + r * d) % p256.N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def _es256_sign_digest(d: int, digest: bytes) -> bytes:
    e = int.from_bytes(digest, "big")
    while True:
        nonce = secrets.randbelow(p256.N - 1) + 1
        point = p256.scalar_mult(nonce)
        assert point is not None
        r = point[0] % p256.N
        s = pow(nonce, -1, p256.N) * (e + r * d) % p256.N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


@dataclass
class _HeldKey:
    alg: str
    secret: int | bytes  # P-256 scalar or Ed25519 seed — never leaves the fake KMS

    @property
    def public(self) -> bytes:
        if self.alg == ALG_ES256:
            assert isinstance(self.secret, int)
            point = p256.scalar_mult(self.secret)
            assert point is not None
            return p256.encode_public_key(point)
        assert isinstance(self.secret, bytes)
        return ed25519.public_key(self.secret)


def _p256_key() -> _HeldKey:
    return _HeldKey(ALG_ES256, secrets.randbelow(p256.N - 1) + 1)


def _ed25519_key(seed: bytes = bytes(range(64, 96))) -> _HeldKey:
    return _HeldKey(ALG_EDDSA, seed)


class FakeAwsKmsClient:
    """Shaped like ``boto3.client("kms")``: GetPublicKey + Sign, keyword arguments, dict replies."""

    SPECS = {ALG_ES256: "ECC_NIST_P256", ALG_EDDSA: "ECC_NIST_EDWARDS25519"}
    ALGS = {ALG_ES256: ["ECDSA_SHA_256"], ALG_EDDSA: ["ED25519_SHA_512", "ED25519_PH_SHA_512"]}

    def __init__(self, keys: dict[str, _HeldKey]) -> None:
        self._keys = keys
        self.sign_calls: list[dict[str, Any]] = []
        self.fail_sign = False
        self.overrides: dict[str, Any] = {}

    def get_public_key(self, **kwargs: Any) -> Mapping[str, Any]:
        key = self._keys[kwargs["KeyId"]]
        reply: dict[str, Any] = {
            "KeyId": kwargs["KeyId"],
            "PublicKey": spki_from_public_key(key.alg, key.public),
            "KeySpec": self.SPECS[key.alg],
            "KeyUsage": "SIGN_VERIFY",
            "SigningAlgorithms": self.ALGS[key.alg],
        }
        reply.update(self.overrides)
        return reply

    def sign(self, **kwargs: Any) -> Mapping[str, Any]:
        self.sign_calls.append(kwargs)
        if self.fail_sign:
            raise RuntimeError("AccessDeniedException")
        key = self._keys[kwargs["KeyId"]]
        if key.alg == ALG_ES256:
            assert kwargs["MessageType"] == "DIGEST"
            assert kwargs["SigningAlgorithm"] == "ECDSA_SHA_256"
            assert isinstance(key.secret, int)
            raw = _es256_sign_digest(key.secret, kwargs["Message"])
            return {"Signature": ecdsa_raw_to_der(raw), "SigningAlgorithm": "ECDSA_SHA_256"}
        assert kwargs["MessageType"] == "RAW"
        assert kwargs["SigningAlgorithm"] == "ED25519_SHA_512"
        assert isinstance(key.secret, bytes)
        return {"Signature": ed25519.sign(kwargs["Message"], key.secret)}


@dataclass
class _GcpPublicKey:
    pem: str
    algorithm: Any
    name: str


@dataclass
class _GcpSignResponse:
    signature: bytes
    name: str


class _Enum:
    """Stands in for a proto-plus enum value (``.name`` carries the algorithm)."""

    def __init__(self, name: str) -> None:
        self.name = name


class FakeGcpKmsClient:
    """Shaped like ``google.cloud.kms.KeyManagementServiceClient``: request mappings in, messages
    with attributes out."""

    ALGS = {ALG_ES256: "EC_SIGN_P256_SHA256", ALG_EDDSA: "EC_SIGN_ED25519"}

    def __init__(self, keys: dict[str, _HeldKey]) -> None:
        self._keys = keys
        self.sign_requests: list[Mapping[str, Any]] = []
        self.answer_name: str | None = None

    def get_public_key(self, *, request: Mapping[str, Any]) -> Any:
        key = self._keys[request["name"]]
        pem = pem_from_der(spki_from_public_key(key.alg, key.public))
        return _GcpPublicKey(pem, _Enum(self.ALGS[key.alg]), self.answer_name or request["name"])

    def asymmetric_sign(self, *, request: Mapping[str, Any]) -> Any:
        self.sign_requests.append(request)
        key = self._keys[request["name"]]
        name = self.answer_name or request["name"]
        if key.alg == ALG_ES256:
            assert "data" not in request
            assert isinstance(key.secret, int)
            raw = _es256_sign_digest(key.secret, request["digest"]["sha256"])
            return _GcpSignResponse(ecdsa_raw_to_der(raw), name)
        assert "digest" not in request
        assert isinstance(key.secret, bytes)
        return _GcpSignResponse(ed25519.sign(request["data"], key.secret), name)


def _claims(**extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "sub": "stu_1",
        "role": "student",
        "iss": "taleem-identity",
        "aud": "taleem-core-api",
        "exp": int(time.time()) + 600,
    }
    return {**base, **extra}


def _prod(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": Environment.PRODUCTION,
        "data_kek_hex": "5c" * 32,  # a real (non-development) data KEK (alembic 0035)
        "jwt_signing_seed_hex": "",
        "database_url": "postgresql+psycopg://u@h/db",
        "offline_signing_seed_hex": "11" * 32,
    }
    return Settings(**{**base, **overrides})  # type: ignore[arg-type]


# ------------------------------------------------------------------------------ P-256 primitive


def test_p256_curve_parameters_are_consistent() -> None:
    assert p256.is_on_curve(p256.GX, p256.GY)
    assert p256.scalar_mult(p256.N) is None  # n·G is the point at infinity


def test_p256_matches_the_rfc6979_vector() -> None:
    assert p256.scalar_mult(RFC6979_X) == (RFC6979_UX, RFC6979_UY)
    k = 0xA6E3C57DD01ABE90086538398355DD4C3B17AA873382B0F24D6129493D8AAD60
    sig = _es256_sign(RFC6979_X, b"sample", k)
    assert sig == RFC6979_R.to_bytes(32, "big") + RFC6979_S.to_bytes(32, "big")
    public = p256.encode_public_key((RFC6979_UX, RFC6979_UY))
    assert p256.verify(sig, b"sample", public)
    assert not p256.verify(sig, b"samplf", public)


def test_p256_verifies_an_independent_webcrypto_signature() -> None:
    assert p256.verify(WEBCRYPTO_SIG, WEBCRYPTO_MSG, WEBCRYPTO_PUB)
    assert not p256.verify(WEBCRYPTO_SIG, WEBCRYPTO_MSG + b".", WEBCRYPTO_PUB)
    flipped = bytes([WEBCRYPTO_SIG[0] ^ 1]) + WEBCRYPTO_SIG[1:]
    assert not p256.verify(flipped, WEBCRYPTO_MSG, WEBCRYPTO_PUB)


@pytest.mark.parametrize(
    "signature",
    [
        b"",
        b"\x00" * 64,  # r = s = 0
        p256.N.to_bytes(32, "big") + (1).to_bytes(32, "big"),  # r = n (out of range)
        WEBCRYPTO_SIG[:63],
    ],
)
def test_p256_refuses_out_of_range_or_malformed_signatures(signature: bytes) -> None:
    assert not p256.verify(signature, WEBCRYPTO_MSG, WEBCRYPTO_PUB)


def test_p256_refuses_a_point_off_the_curve() -> None:
    off_curve = WEBCRYPTO_PUB[:-1] + bytes([WEBCRYPTO_PUB[-1] ^ 1])
    with pytest.raises(ValueError, match="not a point on the curve"):
        p256.decode_public_key(off_curve)
    assert not p256.verify(WEBCRYPTO_SIG, WEBCRYPTO_MSG, off_curve)
    with pytest.raises(ValueError, match="uncompressed"):
        p256.decode_public_key(b"\x02" + WEBCRYPTO_PUB[1:33])


# ------------------------------------------------------------------------------ encodings


def test_spki_and_pem_round_trip_for_both_key_types() -> None:
    assert public_key_from_spki(WEBCRYPTO_SPKI) == (ALG_ES256, WEBCRYPTO_PUB)
    ed_pub = ed25519.public_key(bytes(32))
    der = spki_from_public_key(ALG_EDDSA, ed_pub)
    assert public_key_from_spki(der_from_pem(pem_from_der(der))) == (ALG_EDDSA, ed_pub)


@pytest.mark.parametrize(
    "der",
    [
        WEBCRYPTO_SPKI + b"\x00",  # trailing bytes
        WEBCRYPTO_SPKI[:-1],  # truncated
        bytes.fromhex("30820122300d06092a864886f70d01010105000382010f00"),  # RSA prefix
    ],
)
def test_spki_parsing_is_strict(der: bytes) -> None:
    with pytest.raises(KeyEncodingError):
        public_key_from_spki(der)


def test_ecdsa_der_round_trip_including_high_bit_components() -> None:
    raw = (0x80 << 248).to_bytes(32, "big") + (1).to_bytes(32, "big")
    der = ecdsa_raw_to_der(raw)
    assert der[3] == 33  # r needed a leading zero byte
    assert ecdsa_der_to_raw(der) == raw
    assert ecdsa_der_to_raw(ecdsa_raw_to_der(WEBCRYPTO_SIG)) == WEBCRYPTO_SIG


@pytest.mark.parametrize(
    "der",
    [
        bytes.fromhex("3006020100020101"),  # r = 0
        bytes.fromhex("300702020001020101"),  # non-minimal r
        bytes.fromhex("3006020181020101"),  # negative r
        bytes.fromhex("30070201010201010000"),  # length mismatch / trailing bytes
    ],
)
def test_ecdsa_der_parsing_is_strict(der: bytes) -> None:
    with pytest.raises(KeyEncodingError):
        ecdsa_der_to_raw(der)


def test_thumbprint_is_stable_and_key_specific() -> None:
    assert jwk_thumbprint(ALG_ES256, WEBCRYPTO_PUB) == jwk_thumbprint(ALG_ES256, WEBCRYPTO_PUB)
    other = p256.encode_public_key((RFC6979_UX, RFC6979_UY))
    assert jwk_thumbprint(ALG_ES256, WEBCRYPTO_PUB) != jwk_thumbprint(ALG_ES256, other)
    assert len(jwk_thumbprint(ALG_EDDSA, ed25519.public_key(bytes(32)))) == 43


# ------------------------------------------------------------------------------ verifier


def test_es256_keys_round_trip_through_jwk_and_csv() -> None:
    key = VerifyKey("kid-ec", WEBCRYPTO_PUB, ALG_ES256)
    jwk = key.jwk()
    assert jwk["kty"] == "EC" and jwk["crv"] == "P-256" and jwk["alg"] == "ES256"
    assert "d" not in jwk  # public members only
    assert verify_key_from_jwk(jwk) == key
    parsed = parse_verify_keys(f"kid-ec:{WEBCRYPTO_PUB.hex()},kid-ed:{'ab' * 32}")
    assert [(k.kid, k.alg) for k in parsed] == [("kid-ec", "ES256"), ("kid-ed", "EdDSA")]


def test_algorithm_confusion_between_es256_and_eddsa_is_refused() -> None:
    """A kid always names a key of one algorithm; a token cannot switch it."""
    ec = _p256_key()
    ed_seed = bytes(range(32, 64))
    keyset = KeySet(
        (
            VerifyKey("shared-ec", ec.public, ALG_ES256),
            VerifyKey("shared-ed", ed25519.public_key(ed_seed), ALG_EDDSA),
        )
    )
    verifier = TokenVerifier(keyset=keyset, issuer="taleem-identity", audience="taleem-core-api")
    # An EdDSA token claiming the ES256 key's kid.
    from taleem_core.auth.signer import EnvSeedSigner

    forged = sign_eddsa(_claims(), EnvSeedSigner("shared-ec", ed_seed))
    with pytest.raises(Problem, match="Unauthorized"):
        verifier.verify(forged)
    # An ES256 token claiming the Ed25519 key's kid.
    signer = KmsSigner(
        kid="shared-ed",
        key_ref="ref",
        public_key=ec.public,
        remote_sign=lambda _r, m: _es256_sign(int(ec.secret), m),
        algorithm=ALG_ES256,
    )
    with pytest.raises(Problem):
        verifier.verify(sign_jws(_claims(), signer))


def test_es256_tokens_verify_and_reject_tampering() -> None:
    ec = _p256_key()
    signer = KmsSigner(
        kid="ec-1",
        key_ref="ref",
        public_key=ec.public,
        remote_sign=lambda _r, m: _es256_sign(int(ec.secret), m),
        algorithm=ALG_ES256,
    )
    verifier = TokenVerifier(
        keyset=KeySet((verify_key_from_jwk(signer.public_jwk()),)),
        issuer="taleem-identity",
        audience="taleem-core-api",
        allow_hs256=False,
    )
    token = sign_jws(_claims(), signer)
    assert verifier.verify(token).sub == "stu_1"
    head, payload, sig = token.split(".")
    with pytest.raises(Problem):
        verifier.verify(f"{head}.{payload[:-2]}AA.{sig}")
    with pytest.raises(Problem):
        verifier.verify(sign_jws(_claims(exp=int(time.time()) - 1), signer))


# ------------------------------------------------------------------------------ AWS KMS adapter


@pytest.mark.parametrize("key", [_p256_key(), _ed25519_key()], ids=["ES256", "EdDSA"])
def test_aws_kms_signs_tokens_that_verify(key: _HeldKey) -> None:
    client = FakeAwsKmsClient({AWS_ARN: key})
    signer = build_token_signer(
        backend="aws-kms",
        kid="token-2026-12",
        kms_key_ref=AWS_ARN,
        kms_provider=AwsKmsProvider(client),
    )
    assert isinstance(signer, KmsSigner) and signer.algorithm == key.alg
    token = sign_jws(_claims(), signer)
    verifier = TokenVerifier(
        keyset=KeySet((verify_key_from_jwk(signer.public_jwk()),)),
        issuer="taleem-identity",
        audience="taleem-core-api",
        allow_hs256=False,
    )
    assert verifier.verify(token).role == "student"
    call = client.sign_calls[-1]
    signing_input = token.rsplit(".", 1)[0].encode()
    if key.alg == ALG_ES256:
        # Only a digest crosses the boundary for ECDSA (no 4 KiB message limit, no claim text).
        assert call["Message"] == hashlib.sha256(signing_input).digest()
    else:
        assert call["Message"] == signing_input


@pytest.mark.parametrize(
    ("override", "match"),
    [
        ({"KeyUsage": "ENCRYPT_DECRYPT"}, "SIGN_VERIFY"),
        ({"KeySpec": "RSA_2048"}, "not supported"),
        ({"KeySpec": "ECC_NIST_EDWARDS25519"}, "does not match"),
        ({"SigningAlgorithms": ["ECDSA_SHA_384"]}, "does not offer"),
        ({"PublicKey": None}, "no DER public key"),
    ],
)
def test_aws_kms_refuses_unsuitable_keys_at_startup(override: dict[str, Any], match: str) -> None:
    client = FakeAwsKmsClient({AWS_ARN: _p256_key()})
    client.overrides = override
    with pytest.raises(SignerConfigurationError, match=match):
        build_token_signer(
            backend="aws-kms", kid="k", kms_key_ref=AWS_ARN, kms_provider=AwsKmsProvider(client)
        )


def test_aws_kms_failures_are_signer_errors_and_counted() -> None:
    client = FakeAwsKmsClient({AWS_ARN: _p256_key()})
    signer = build_token_signer(
        backend="aws-kms", kid="k", kms_key_ref=AWS_ARN, kms_provider=AwsKmsProvider(client)
    )
    assert signer is not None
    client.fail_sign = True
    with pytest.raises(SignerError, match="RuntimeError"):
        signer.sign(b"m")
    assert registry().counter_value("taleem_signer_errors_total", kind="remote") == 1


def test_a_kms_that_signs_with_another_key_is_caught() -> None:
    """The alias was re-pointed (or the wrong key ARN is used): signatures stop verifying against
    the public key read at startup, and the signer refuses them instead of issuing bad tokens."""
    good, other = _p256_key(), _p256_key()
    keys = {AWS_ARN: good}
    client = FakeAwsKmsClient(keys)
    signer = build_token_signer(
        backend="aws-kms", kid="k", kms_key_ref=AWS_ARN, kms_provider=AwsKmsProvider(client)
    )
    assert signer is not None
    keys[AWS_ARN] = other
    with pytest.raises(SignerError, match="does not verify"):
        signer.sign(b"m")
    assert registry().counter_value("taleem_signer_errors_total", kind="invalid_signature") == 1


def test_the_public_key_pin_must_match() -> None:
    key = _p256_key()
    client = FakeAwsKmsClient({AWS_ARN: key})
    provider = AwsKmsProvider(client)
    assert build_token_signer(
        backend="aws-kms",
        kid="k",
        kms_key_ref=AWS_ARN,
        kms_public_key_hex=key.public.hex(),
        kms_provider=provider,
    )
    with pytest.raises(SignerConfigurationError, match="does not match"):
        build_token_signer(
            backend="aws-kms",
            kid="k",
            kms_key_ref=AWS_ARN,
            kms_public_key_hex=_p256_key().public.hex(),
            kms_provider=provider,
        )


# ------------------------------------------------------------------------------ GCP KMS adapter


@pytest.mark.parametrize("key", [_p256_key(), _ed25519_key()], ids=["ES256", "EdDSA"])
def test_gcp_kms_signs_tokens_that_verify(key: _HeldKey) -> None:
    client = FakeGcpKmsClient({GCP_VERSION: key})
    signer = build_token_signer(
        backend="gcp-kms",
        kid="token-v2",
        kms_key_ref=GCP_VERSION,
        kms_provider=GcpKmsProvider(client),
    )
    assert signer is not None and signer.algorithm == key.alg
    token = sign_jws(_claims(), signer)
    keyset = KeySet((verify_key_from_jwk(signer.public_jwk()),))
    assert TokenVerifier(keyset=keyset, allow_hs256=False).verify(token).sub == "stu_1"
    request = client.sign_requests[-1]
    assert ("digest" in request) is (key.alg == ALG_ES256)


def test_gcp_kms_requires_a_key_version_and_checks_the_answering_version() -> None:
    client = FakeGcpKmsClient({GCP_VERSION: _p256_key()})
    provider = GcpKmsProvider(client)
    with pytest.raises(SignerConfigurationError, match="CryptoKeyVersion"):
        build_token_signer(
            backend="gcp-kms",
            kid="k",
            kms_key_ref="projects/p/locations/l/keyRings/r/cryptoKeys/token",
            kms_provider=provider,
        )
    signer = build_token_signer(
        backend="gcp-kms", kid="k", kms_key_ref=GCP_VERSION, kms_provider=provider
    )
    assert signer is not None
    client.answer_name = GCP_VERSION_OLD
    with pytest.raises(SignerError):
        signer.sign(b"m")


def test_gcp_kms_refuses_unsupported_algorithms() -> None:
    client = FakeGcpKmsClient({GCP_VERSION: _p256_key()})
    client.ALGS = {ALG_ES256: "RSA_SIGN_PSS_2048_SHA256", ALG_EDDSA: "EC_SIGN_ED25519"}
    with pytest.raises(SignerConfigurationError, match="not supported"):
        build_token_signer(
            backend="gcp-kms",
            kid="k",
            kms_key_ref=GCP_VERSION,
            kms_provider=GcpKmsProvider(client),
        )


# ------------------------------------------------------------------------------ rotation + kid


def test_a_kms_key_on_the_default_kid_is_published_under_its_thumbprint() -> None:
    key = _p256_key()
    settings = _prod(signer_backend="aws-kms", kms_token_key_ref=AWS_ARN)
    ctx = build_auth_context(
        settings, kms_provider=AwsKmsProvider(FakeAwsKmsClient({AWS_ARN: key}))
    )
    assert ctx.signer is not None
    assert ctx.signer.kid == jwk_thumbprint(ALG_ES256, key.public)
    explicit = _prod(
        signer_backend="aws-kms", kms_token_key_ref=AWS_ARN, jwt_signing_kid="token-2026-12"
    )
    ctx2 = build_auth_context(
        explicit, kms_provider=AwsKmsProvider(FakeAwsKmsClient({AWS_ARN: key}))
    )
    assert ctx2.signer is not None and ctx2.signer.kid == "token-2026-12"


def test_rotation_overlap_publishes_current_and_previous_kms_keys() -> None:
    """Rotate: new key signs, the previous key stays published (and verifying) until its last
    token expires, then is dropped from configuration."""
    old, new = _p256_key(), _p256_key()
    client = FakeAwsKmsClient({AWS_ARN: new, AWS_ARN_OLD: old})
    provider = AwsKmsProvider(client)

    # Before rotation: the old key signs a token that is still live after the switch.
    before = build_auth_context(
        _prod(signer_backend="aws-kms", kms_token_key_ref=AWS_ARN_OLD, jwt_signing_kid="t-1"),
        kms_provider=provider,
    )
    assert before.signer is not None
    old_token = sign_jws(_claims(), before.signer)

    during = build_auth_context(
        _prod(
            signer_backend="aws-kms",
            kms_token_key_ref=AWS_ARN,
            jwt_signing_kid="t-2",
            kms_token_previous_key_refs=f"t-1={AWS_ARN_OLD}",
        ),
        kms_provider=provider,
    )
    assert [k["kid"] for k in during.keyset.jwks()["keys"]] == ["t-2", "t-1"]
    assert all("d" not in k for k in during.keyset.jwks()["keys"])
    assert during.signer is not None
    assert during.verifier.verify(old_token).sub == "stu_1"
    assert during.verifier.verify(sign_jws(_claims(), during.signer)).sub == "stu_1"

    after = build_auth_context(
        _prod(signer_backend="aws-kms", kms_token_key_ref=AWS_ARN, jwt_signing_kid="t-2"),
        kms_provider=provider,
    )
    assert [k["kid"] for k in after.keyset.jwks()["keys"]] == ["t-2"]
    with pytest.raises(Problem):
        after.verifier.verify(old_token)


def test_previous_key_refs_parse_kids_without_splitting_resource_names() -> None:
    assert parse_previous_key_refs(f"old={GCP_VERSION_OLD}, {AWS_ARN_OLD} ,") == [
        ("old", GCP_VERSION_OLD),
        ("", AWS_ARN_OLD),
    ]


def test_previous_key_refs_need_a_kms_provider_backend() -> None:
    settings = Settings(
        jwt_signing_seed_hex="22" * 32, kms_token_previous_key_refs=f"t-1={AWS_ARN_OLD}"
    )
    with pytest.raises(SignerConfigurationError, match="PREVIOUS_KEY_REFS"):
        build_auth_context(settings)


def test_an_unreadable_previous_key_fails_startup() -> None:
    client = FakeAwsKmsClient({AWS_ARN: _p256_key()})
    settings = _prod(
        signer_backend="aws-kms",
        kms_token_key_ref=AWS_ARN,
        kms_token_previous_key_refs=AWS_ARN_OLD,
    )
    with pytest.raises(SignerConfigurationError, match="previous key"):
        build_auth_context(settings, kms_provider=AwsKmsProvider(client))


# ------------------------------------------------------------------------------ app + config


def test_production_app_serves_the_kms_key_in_jwks_and_accepts_its_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = _p256_key()
    client = FakeAwsKmsClient({AWS_ARN: key})
    seen: dict[str, str] = {}

    def fake_default(backend: str, *, region: str = "") -> AwsKmsProvider:
        seen["backend"], seen["region"] = backend, region
        return AwsKmsProvider(client)

    monkeypatch.setattr(kms_providers, "default_provider", fake_default)
    settings = _prod(
        signer_backend="AWS_KMS",
        kms_token_key_ref=AWS_ARN,
        kms_region="region-x",
        jwt_signing_kid="token-2026-12",
        database_url="",  # in-memory SQLite for the harness (create_app does not re-check config)
    )
    _assert_production_safe(_prod(signer_backend="aws-kms", kms_token_key_ref=AWS_ARN))
    app = create_app(settings)
    assert seen == {"backend": "aws-kms", "region": "region-x"}
    c = TestClient(app)
    jwks = c.get("/.well-known/jwks.json").json()
    assert jwks["keys"][0]["kid"] == "token-2026-12"
    assert jwks["keys"][0]["alg"] == "ES256"
    token = sign_jws({**_claims(sub="sys-1", role="system")}, app.state.auth.signer)
    assert (
        c.get("/v1/skeleton/protected", headers={"Authorization": f"Bearer {token}"}).status_code
        == 200
    )


def test_the_provider_backend_without_its_sdk_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_sdk(name: str) -> Any:
        raise ImportError(name)

    monkeypatch.setattr(kms_providers.importlib, "import_module", no_sdk)
    with pytest.raises(SignerConfigurationError, match=r"taleem-core\[aws-kms\]"):
        default_provider("aws-kms")
    with pytest.raises(SignerConfigurationError, match=r"taleem-core\[gcp-kms\]"):
        default_provider("gcp-kms")
    settings = _prod(signer_backend="gcp-kms", kms_token_key_ref=GCP_VERSION, database_url="")
    with pytest.raises(SignerConfigurationError):
        create_app(settings)


def test_default_provider_builds_the_sdk_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[tuple[str, Any]] = []

    class _Boto3:
        @staticmethod
        def client(service: str, region_name: str | None = None) -> FakeAwsKmsClient:
            built.append((service, region_name))
            return FakeAwsKmsClient({})

    class _GcpKms:
        @staticmethod
        def KeyManagementServiceClient() -> FakeGcpKmsClient:  # noqa: N802 (SDK name)
            built.append(("gcp", None))
            return FakeGcpKmsClient({})

    modules = {"boto3": _Boto3, "google.cloud.kms": _GcpKms}
    monkeypatch.setattr(kms_providers.importlib, "import_module", lambda n: modules[n])
    assert isinstance(default_provider("aws-kms", region="r1"), AwsKmsProvider)
    assert isinstance(default_provider("gcp-kms"), GcpKmsProvider)
    assert built == [("kms", "r1"), ("gcp", None)]


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"signer_backend": "aws-kms"}, "needs TALEEM_KMS_TOKEN_KEY_REF"),
        (
            {
                "signer_backend": "gcp-kms",
                "kms_token_key_ref": GCP_VERSION,
                "jwt_signing_seed_hex": "22" * 32,
            },
            "must be unset",
        ),
        (
            {
                "signer_backend": "aws-kms",
                "kms_token_key_ref": AWS_ARN,
                "kms_token_public_key_hex": "abcd",
            },
            "TALEEM_KMS_TOKEN_PUBLIC_KEY must be",
        ),
    ],
)
def test_production_config_checks_for_kms_backends(
    overrides: dict[str, object], match: str
) -> None:
    with pytest.raises(InsecureConfigurationError, match=match):
        _assert_production_safe(_prod(**overrides))


def test_production_accepts_a_complete_kms_configuration() -> None:
    _assert_production_safe(_prod(signer_backend="gcp-kms", kms_token_key_ref=GCP_VERSION))
    _assert_production_safe(
        _prod(
            signer_backend="aws-kms",
            kms_token_key_ref=AWS_ARN,
            kms_token_public_key_hex=WEBCRYPTO_PUB.hex(),
        )
    )
