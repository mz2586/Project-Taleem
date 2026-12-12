"""The records signer and its public key ring, over the platform ``Signer`` port (FD-14).

Issued report cards and transcripts are signed through ``auth.signer.Signer``; this module only
chooses which one. Today the only backend that can be built from configuration is the environment
seed (``EnvSeedSigner``), which FD-14 classes as dev / test / synthetic pilot. So:

* **Development / test** (``production=False``): with no ``TALEEM_RECORDS_SIGNING_SEED`` a fixed,
  well-known **development** seed is used under the kid ``dev-records-ed25519-1``. Anything it
  signs says so (``development_key: true``) and a production key ring never trusts it.
* **Production**: no seed, the development seed, or a ``dev-`` kid gives **no signer**, and
  issuing is refused (503 ``RECORDS_SIGNING_UNAVAILABLE``) rather than producing an unsigned or
  dev-signed record. A real environment seed is accepted under a non-``dev-`` kid, but a KMS/HSM
  key (FD-14) is a release condition before records are given to anyone outside the platform.

The key ring is the current signer's public key plus any retired public keys
(``TALEEM_RECORDS_VERIFICATION_KEYS="kid:hexpub,…"``), so documents signed before a rotation still
verify.
"""

from __future__ import annotations

from collections.abc import Mapping

from ....auth.keys import VerifyKey, parse_verify_keys
from ....auth.signer import (
    EnvSeedSigner,
    Signer,
    ed25519_jwk,
    public_key_from_jwk,
)
from ..domain.document import DEV_KID_PREFIX

# A fixed development seed (bytes 0x20..0x3f). Dev/local/test only — never trusted in production.
DEFAULT_RECORDS_DEV_SEED = "202122232425262728292a2b2c2d2e2f303132333435363738393a3b3c3d3e3f"
DEV_RECORDS_KID = "dev-records-ed25519-1"


def build_records_signer(*, seed_hex: str, kid: str, production: bool) -> Signer | None:
    """The records signer for this deployment, or None when production has no usable key."""
    seed = seed_hex.strip().lower()
    if not seed or seed == DEFAULT_RECORDS_DEV_SEED:
        return (
            None
            if production
            else EnvSeedSigner.from_hex(DEV_RECORDS_KID, DEFAULT_RECORDS_DEV_SEED)
        )
    chosen = kid.strip() or DEV_RECORDS_KID
    if production and chosen.startswith(DEV_KID_PREFIX):
        return None
    return EnvSeedSigner.from_hex(chosen, seed)


class StaticKeyRing:
    """``PublicKeyRing``: the signer's public key plus retired ones (public halves only)."""

    def __init__(self, signer: Signer | None, retired: tuple[VerifyKey, ...] = ()) -> None:
        keys: dict[str, bytes] = {k.kid: k.public_key for k in retired}
        if signer is not None:
            keys[signer.kid] = public_key_from_jwk(signer.public_jwk())
        self._keys = keys

    @classmethod
    def from_config(cls, signer: Signer | None, retired_spec: str) -> StaticKeyRing:
        return cls(signer, parse_verify_keys(retired_spec or ""))

    def keys(self) -> Mapping[str, bytes]:
        return dict(self._keys)

    def jwks(self) -> dict[str, list[dict[str, str]]]:
        return {"keys": [ed25519_jwk(kid, pub) for kid, pub in sorted(self._keys.items())]}
