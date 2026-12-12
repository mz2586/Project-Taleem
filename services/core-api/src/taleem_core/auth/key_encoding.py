"""Strict encodings for public keys and signatures exchanged with a KMS (pure-stdlib).

KMS providers hand public keys back as DER ``SubjectPublicKeyInfo`` (AWS) or its PEM wrapping
(Google Cloud), and ECDSA signatures as a DER ``ECDSA-Sig-Value``. JWS wants raw bytes: a 32-byte
Ed25519 key, a 65-byte uncompressed P-256 point, and a 64-byte ``r || s`` signature (RFC 7518 §3.4).

DER is canonical, so a ``SubjectPublicKeyInfo`` for either key type is a fixed prefix followed by
the key: matching the exact prefix is both the simplest and the strictest parser. Anything else
(another curve, RSA, a compressed point, trailing bytes) is refused.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json

from ..platform import p256

ALG_EDDSA = "EdDSA"
ALG_ES256 = "ES256"

# SEQUENCE { SEQUENCE { OID 1.3.101.112 (Ed25519) }, BIT STRING (0 unused bits) }
_SPKI_ED25519_PREFIX = bytes.fromhex("302a300506032b6570032100")
# SEQUENCE { SEQUENCE { OID id-ecPublicKey, OID prime256v1 }, BIT STRING (0 unused bits) }
_SPKI_P256_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")


class KeyEncodingError(ValueError):
    """A key or signature is not in the one encoding this module accepts."""


def public_key_from_spki(der: bytes) -> tuple[str, bytes]:
    """``(jws_alg, raw_public_key)`` from a DER SubjectPublicKeyInfo (Ed25519 or P-256 only)."""
    if der.startswith(_SPKI_ED25519_PREFIX) and len(der) == len(_SPKI_ED25519_PREFIX) + 32:
        return ALG_EDDSA, der[len(_SPKI_ED25519_PREFIX) :]
    if der.startswith(_SPKI_P256_PREFIX) and len(der) == len(_SPKI_P256_PREFIX) + 65:
        raw = der[len(_SPKI_P256_PREFIX) :]
        try:
            p256.decode_public_key(raw)
        except ValueError as exc:
            raise KeyEncodingError(str(exc)) from None
        return ALG_ES256, raw
    raise KeyEncodingError("public key is neither an Ed25519 nor a P-256 SubjectPublicKeyInfo")


def spki_from_public_key(alg: str, raw: bytes) -> bytes:
    """The DER SubjectPublicKeyInfo for a raw public key (used by tests and tooling)."""
    if alg == ALG_EDDSA and len(raw) == 32:
        return _SPKI_ED25519_PREFIX + raw
    if alg == ALG_ES256 and len(raw) == 65:
        return _SPKI_P256_PREFIX + raw
    raise KeyEncodingError(f"cannot encode a {len(raw)}-byte {alg} public key")


def der_from_pem(pem: str) -> bytes:
    """The DER body of a single ``PUBLIC KEY`` PEM block."""
    lines = [line.strip() for line in pem.strip().splitlines() if line.strip()]
    if (
        len(lines) < 3
        or lines[0] != "-----BEGIN PUBLIC KEY-----"
        or lines[-1] != "-----END PUBLIC KEY-----"
    ):
        raise KeyEncodingError("expected one PEM 'PUBLIC KEY' block")
    try:
        return base64.b64decode("".join(lines[1:-1]), validate=True)
    except (ValueError, binascii.Error):
        raise KeyEncodingError("PEM body is not base64") from None


def pem_from_der(der: bytes) -> str:
    body = base64.b64encode(der).decode("ascii")
    lines = [body[i : i + 64] for i in range(0, len(body), 64)]
    return "-----BEGIN PUBLIC KEY-----\n" + "\n".join(lines) + "\n-----END PUBLIC KEY-----\n"


def _read_der_integer(data: bytes, offset: int) -> tuple[int, int]:
    if offset + 2 > len(data) or data[offset] != 0x02:
        raise KeyEncodingError("expected a DER INTEGER")
    length = data[offset + 1]
    start = offset + 2
    end = start + length
    if length == 0 or length > 33 or end > len(data):
        raise KeyEncodingError("bad DER INTEGER length")
    body = data[start:end]
    if body[0] & 0x80:
        raise KeyEncodingError("negative DER INTEGER")
    if length > 1 and body[0] == 0 and not body[1] & 0x80:
        raise KeyEncodingError("non-minimal DER INTEGER")
    return int.from_bytes(body, "big"), end


def ecdsa_der_to_raw(der: bytes) -> bytes:
    """A DER ``ECDSA-Sig-Value`` (P-256) as the 64-byte JWS ``r || s``."""
    if len(der) < 8 or der[0] != 0x30 or der[1] != len(der) - 2:
        raise KeyEncodingError("expected a DER SEQUENCE spanning the whole signature")
    r, offset = _read_der_integer(der, 2)
    s, offset = _read_der_integer(der, offset)
    if offset != len(der):
        raise KeyEncodingError("trailing bytes after the ECDSA signature")
    if not (1 <= r < p256.N and 1 <= s < p256.N):
        raise KeyEncodingError("ECDSA signature component out of range")
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def _der_integer(value: int) -> bytes:
    body = value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")
    if body[0] & 0x80:
        body = b"\x00" + body
    return b"\x02" + bytes([len(body)]) + body


def ecdsa_raw_to_der(raw: bytes) -> bytes:
    """The DER form of a 64-byte ``r || s`` (what a KMS returns; used by test fakes)."""
    if len(raw) != 64:
        raise KeyEncodingError("ES256 signature must be 64 bytes")
    body = _der_integer(int.from_bytes(raw[:32], "big")) + _der_integer(
        int.from_bytes(raw[32:], "big")
    )
    return b"\x30" + bytes([len(body)]) + body


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def public_jwk(kid: str, alg: str, raw: bytes) -> dict[str, str]:
    """A public signing key as a JWK: OKP/Ed25519 (RFC 8037) or EC/P-256 (RFC 7518 §6.2)."""
    if alg == ALG_EDDSA:
        if len(raw) != 32:
            raise KeyEncodingError("Ed25519 public key must be 32 bytes")
        return {
            "kty": "OKP",
            "crv": "Ed25519",
            "kid": kid,
            "use": "sig",
            "alg": alg,
            "x": _b64url(raw),
        }
    if alg == ALG_ES256:
        try:
            p256.decode_public_key(raw)
        except ValueError as exc:
            raise KeyEncodingError(str(exc)) from None
        return {
            "kty": "EC",
            "crv": "P-256",
            "kid": kid,
            "use": "sig",
            "alg": alg,
            "x": _b64url(raw[1:33]),
            "y": _b64url(raw[33:]),
        }
    raise KeyEncodingError(f"unsupported signing algorithm {alg!r}")


def jwk_thumbprint(alg: str, raw: bytes) -> str:
    """RFC 7638 JWK thumbprint (SHA-256, base64url): a kid derived from the key itself."""
    jwk = public_jwk("", alg, raw)
    members = ("crv", "kty", "x") if alg == ALG_EDDSA else ("crv", "kty", "x", "y")
    canonical = json.dumps({m: jwk[m] for m in members}, separators=(",", ":"), sort_keys=True)
    return _b64url(hashlib.sha256(canonical.encode("utf-8")).digest())
