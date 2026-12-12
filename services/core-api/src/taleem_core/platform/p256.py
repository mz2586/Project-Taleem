"""ECDSA over NIST P-256 with SHA-256 (JWS ``ES256``) — pure-stdlib *verification*.

Why this exists: FD-14 recommends a cloud KMS for production signing keys. Every KMS offers P-256
ECDSA; Ed25519 support varies by provider and protection level. The token verifier therefore
accepts ``ES256`` alongside ``EdDSA`` so the key-storage decision is not constrained by the
algorithm. Signing with P-256 happens only *inside* the KMS: this module deliberately has no
production signing function (a pure-Python ECDSA signer is not constant-time, and a private P-256
key must never be held by the application). ``scalar_mult`` and the curve constants are public so
the test suite's fake KMS can produce signatures.

Verification uses public data only, so constant-time arithmetic is not required. Points are kept
in Jacobian coordinates (one modular inversion per verification). Public keys are validated
(range + on-curve; P-256 has cofactor 1) before use.

References: SEC 1 v2 §4.1.4 (verification), FIPS 186-5 / SEC 2 (curve parameters), RFC 7518 §3.4
(the 64-byte ``r || s`` JWS signature encoding).
"""

from __future__ import annotations

import hashlib

# SEC 2 / FIPS 186-5 secp256r1 domain parameters.
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5

PUBLIC_KEY_LENGTH = 65  # SEC 1 uncompressed point: 0x04 || X(32) || Y(32)
SIGNATURE_LENGTH = 64  # JWS ES256: r(32) || s(32)

Affine = tuple[int, int]
_Jacobian = tuple[int, int, int]
_INFINITY: _Jacobian = (1, 1, 0)


def is_on_curve(x: int, y: int) -> bool:
    if not (0 <= x < P and 0 <= y < P):
        return False
    return (y * y - (x * x * x + A * x + B)) % P == 0


def _double(p: _Jacobian) -> _Jacobian:
    x1, y1, z1 = p
    if z1 == 0 or y1 == 0:
        return _INFINITY
    # dbl-2001-b (a = -3).
    delta = z1 * z1 % P
    gamma = y1 * y1 % P
    beta = x1 * gamma % P
    alpha = 3 * (x1 - delta) * (x1 + delta) % P
    x3 = (alpha * alpha - 8 * beta) % P
    z3 = ((y1 + z1) * (y1 + z1) - gamma - delta) % P
    y3 = (alpha * (4 * beta - x3) - 8 * gamma * gamma) % P
    return (x3, y3, z3)


def _add(p: _Jacobian, q: _Jacobian) -> _Jacobian:
    x1, y1, z1 = p
    x2, y2, z2 = q
    if z1 == 0:
        return q
    if z2 == 0:
        return p
    z1z1 = z1 * z1 % P
    z2z2 = z2 * z2 % P
    u1 = x1 * z2z2 % P
    u2 = x2 * z1z1 % P
    s1 = y1 * z2 * z2z2 % P
    s2 = y2 * z1 * z1z1 % P
    h = (u2 - u1) % P
    r = (s2 - s1) % P
    if h == 0:
        return _double(p) if r == 0 else _INFINITY
    hh = h * h % P
    hhh = h * hh % P
    v = u1 * hh % P
    x3 = (r * r - hhh - 2 * v) % P
    y3 = (r * (v - x3) - s1 * hhh) % P
    z3 = z1 * z2 * h % P
    return (x3, y3, z3)


def _to_affine(p: _Jacobian) -> Affine | None:
    x, y, z = p
    if z == 0:
        return None
    z_inv = pow(z, -1, P)
    z_inv2 = z_inv * z_inv % P
    return (x * z_inv2 % P, y * z_inv2 * z_inv % P)


def _jacobian(point: Affine) -> _Jacobian:
    return (point[0], point[1], 1)


def scalar_mult(k: int, point: Affine = (GX, GY)) -> Affine | None:
    """``k * point`` (affine in, affine out; ``None`` is the point at infinity). Not constant-time:
    used for verification and by test fakes, never with a production private scalar."""
    result = _INFINITY
    addend = _jacobian(point)
    k %= N
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _double(addend)
        k >>= 1
    return _to_affine(result)


def _shamir(u1: int, u2: int, q: Affine) -> Affine | None:
    """``u1*G + u2*Q`` with one shared double-and-add ladder (Shamir's trick)."""
    g = _jacobian((GX, GY))
    qj = _jacobian(q)
    gq = _add(g, qj)
    result = _INFINITY
    for bit in range(max(u1.bit_length(), u2.bit_length()) - 1, -1, -1):
        result = _double(result)
        b1 = (u1 >> bit) & 1
        b2 = (u2 >> bit) & 1
        if b1 and b2:
            result = _add(result, gq)
        elif b1:
            result = _add(result, g)
        elif b2:
            result = _add(result, qj)
    return _to_affine(result)


def decode_public_key(public_key: bytes) -> Affine:
    """A validated public point from its 65-byte uncompressed SEC 1 encoding."""
    if len(public_key) != PUBLIC_KEY_LENGTH or public_key[0] != 0x04:
        raise ValueError("P-256 public key must be a 65-byte uncompressed point")
    x = int.from_bytes(public_key[1:33], "big")
    y = int.from_bytes(public_key[33:], "big")
    if not is_on_curve(x, y):
        raise ValueError("P-256 public key is not a point on the curve")
    return (x, y)


def encode_public_key(point: Affine) -> bytes:
    return b"\x04" + point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big")


def verify(signature: bytes, message: bytes, public_key: bytes) -> bool:
    """True iff ``signature`` (JWS ``r || s``) is a valid ES256 signature of ``message``."""
    if len(signature) != SIGNATURE_LENGTH:
        return False
    try:
        q = decode_public_key(public_key)
    except ValueError:
        return False
    r = int.from_bytes(signature[:32], "big")
    s = int.from_bytes(signature[32:], "big")
    if not (1 <= r < N and 1 <= s < N):
        return False
    e = int.from_bytes(hashlib.sha256(message).digest(), "big")
    w = pow(s, -1, N)
    point = _shamir(e * w % N, r * w % N, q)
    if point is None:
        return False
    return point[0] % N == r
