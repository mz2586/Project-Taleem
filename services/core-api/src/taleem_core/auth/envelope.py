"""Envelope encryption of sensitive learner fields at rest, and crypto-shred on erasure.

Master scope package 8; doc 57 §3; FD-14 (key storage, undecided). Three layers:

- **Key-encryption key (KEK)**, behind the ``KekProvider`` port. It wraps and unwraps data keys and
  never encrypts a field itself. Backends (``TALEEM_DATA_KEK_BACKEND``):

  - ``local`` — a 32-byte AES-256-GCM key held in process memory, read from ``TALEEM_DATA_KEK``
    (or ``TALEEM_DATA_KEK_FILE``, the platform secret store). With nothing configured outside
    production a fixed, well-known **development** KEK is used under the kid ``dev-data-kek-1``.
    Production refuses that development KEK (and any ``dev-`` kid) exactly as it refuses the
    development signing seeds: at boot in ``platform.config._assert_production_safe`` and again
    here in ``build_kek_provider``. Which KMS holds the production KEK is the open FD-14 decision.
  - ``kms`` — the generic port for an injected ``KekProvider`` (a KMS adapter, or a test fake).
    Without an injected provider it fails closed rather than falling back to a local key, as the
    signer's ``kms`` backend does.

- **Data keys.** One random AES-256 key per subject (a learner's ``student_ref``, a guardian's
  ``guardian_ref``, or an erased learner's tombstone ref for retained safeguarding records), stored
  only wrapped by the KEK in ``identity.data_key`` (``DataKeyStore``). The wrap binds the key id and
  the subject, so a wrapped key moved onto another subject does not unwrap.

- **Field ciphertext.** AES-256-GCM (PyCA ``cryptography``; nothing here is hand-rolled) under the
  subject's data key, stored as text::

      ev1:<key id, 32 hex>:<nonce, base64url>:<ciphertext + 16-byte tag, base64url>

  The associated data is ``taleem/field/v1|<schema.table>|<column>|<row id>``, so a ciphertext
  copied into another row, column or table does not authenticate. A value that is not in this
  format is a not-yet-backfilled plaintext row and is returned as it is (the backfill is resumable,
  so a database may be part-way through it); every write stores ciphertext.

**Crypto-shred.** Erasing a learner deletes their wrapped data key (``FieldCipher.shred``, called by
the privacy erasure in the same transaction as the identity rows). Any copy of their ciphertext —
including one in a database backup — can then no longer be decrypted by anyone holding the KEK,
*provided the backup does not also hold the deleted key row*: see SECRETS_AND_SIGNING_KEYS.md §6
for the backup condition.

**Blind indexes.** A field used for lookup or uniqueness (a guardian's sign-in email, a learner's
name within a family) is stored as an HMAC-SHA-256 under a dedicated index key (itself a wrapped
data key, under the reserved subject ``~blind-index``), never as plaintext.

Nothing here logs a plaintext, a key or a ciphertext; errors name the table and column only.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..platform.metrics import registry

if TYPE_CHECKING:  # pragma: no cover - typing only
    from sqlalchemy.orm import Session

    from ..platform.config import Settings

ENVELOPE_VERSION = "ev1"
KEK_BACKEND_LOCAL = "local"
KEK_BACKEND_KMS = "kms"  # generic: an injected KekProvider
KEK_BACKENDS = (KEK_BACKEND_LOCAL, KEK_BACKEND_KMS)

# A fixed development KEK (bytes 0x40..0x5f). Dev/local/test only — refused in production.
DEV_DATA_KEK_HEX = "404142434445464748494a4b4c4d4e4f505152535455565758595a5b5c5d5e5f"
DEV_DATA_KEK_ID = "dev-data-kek-1"
DEFAULT_LOCAL_KEK_ID = "local-data-kek-1"
DEV_KEK_PREFIX = "dev-"

# The reserved subject that owns the blind-index key. No student, guardian or tombstone ref can
# take this form (they are ``stu_…`` / ``grd_…`` / ``tomb_…`` style identifiers).
BLIND_INDEX_SUBJECT = "~blind-index"

_KEY_BYTES = 32
_NONCE_BYTES = 12
_KEY_ID = re.compile(r"^[0-9a-f]{32}$")
_BLIND_INDEX = re.compile(r"^[0-9a-f]{64}$")


class EnvelopeError(RuntimeError):
    """A sealed value could not be opened (wrong row, tampered, wrong KEK). Never carries data."""


class DataKeyMissingError(EnvelopeError):
    """The data key a ciphertext names does not exist: the subject was crypto-shredded."""


class KekConfigurationError(ValueError):
    """The configured KEK backend cannot be constructed (fail closed)."""


# ------------------------------------------------------------------------------------ KEK port


class KekProvider(Protocol):
    """Wraps and unwraps data keys. Never encrypts a field, never exports the KEK."""

    @property
    def kek_id(self) -> str: ...

    def wrap(self, data_key: bytes, context: bytes) -> bytes: ...

    def unwrap(self, wrapped: bytes, context: bytes) -> bytes: ...


class LocalKekProvider:
    """AES-256-GCM key wrapping with a KEK held in process memory (development, test, pilot).

    Output is ``nonce (12) || ciphertext+tag``; ``context`` is the associated data.
    """

    name = KEK_BACKEND_LOCAL

    def __init__(self, kek_id: str, key: bytes) -> None:
        if not kek_id:
            raise KekConfigurationError("a KEK needs a key id")
        if len(key) != _KEY_BYTES:
            raise KekConfigurationError("the data KEK must be 32 bytes (64 hex characters)")
        self._kek_id = kek_id
        self._aead = AESGCM(key)

    @classmethod
    def from_hex(cls, kek_id: str, key_hex: str) -> LocalKekProvider:
        try:
            key = bytes.fromhex(key_hex.strip())
        except ValueError:
            raise KekConfigurationError("TALEEM_DATA_KEK must be hex") from None
        return cls(kek_id, key)

    @property
    def kek_id(self) -> str:
        return self._kek_id

    def wrap(self, data_key: bytes, context: bytes) -> bytes:
        nonce = os.urandom(_NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, data_key, context)

    def unwrap(self, wrapped: bytes, context: bytes) -> bytes:
        if len(wrapped) <= _NONCE_BYTES:
            raise EnvelopeError("a wrapped data key is malformed")
        try:
            return self._aead.decrypt(wrapped[:_NONCE_BYTES], wrapped[_NONCE_BYTES:], context)
        except InvalidTag:
            raise EnvelopeError("a data key does not unwrap under the configured KEK") from None


def normalise_kek_backend(backend: str) -> str:
    """``TALEEM_DATA_KEK_BACKEND`` in canonical form (blank -> local)."""
    return backend.strip().lower().replace("_", "-") or KEK_BACKEND_LOCAL


def is_development_kek(kek_hex: str, kek_id: str) -> bool:
    """True when the local KEK is unset, is the well-known development KEK, or has a dev- kid."""
    key = kek_hex.strip().lower()
    return not key or key == DEV_DATA_KEK_HEX or kek_id.strip().startswith(DEV_KEK_PREFIX)


def build_kek_provider(
    *,
    backend: str,
    kek_hex: str = "",
    kek_id: str = "",
    production: bool,
    injected: KekProvider | None = None,
) -> KekProvider:
    """The KEK provider for this deployment.

    - ``local``: ``TALEEM_DATA_KEK``; with none configured, the development KEK outside production.
      Production refuses the development KEK and any ``dev-`` kid (as it refuses the development
      signing seeds), so a real deployment cannot silently encrypt under a published key.
    - ``kms``: the injected provider, or a refusal to start (never a fallback to a local key).
    """
    choice = normalise_kek_backend(backend)
    if choice == KEK_BACKEND_LOCAL:
        if production and is_development_kek(kek_hex, kek_id):
            raise KekConfigurationError(
                "TALEEM_DATA_KEK_BACKEND=local in production needs a real TALEEM_DATA_KEK (not the "
                "development KEK) under a non-dev- TALEEM_DATA_KEK_ID"
            )
        if not kek_hex.strip():
            return LocalKekProvider.from_hex(DEV_DATA_KEK_ID, DEV_DATA_KEK_HEX)
        return LocalKekProvider.from_hex(kek_id.strip() or DEFAULT_LOCAL_KEK_ID, kek_hex)
    if choice == KEK_BACKEND_KMS:
        if injected is None:
            raise KekConfigurationError(
                "TALEEM_DATA_KEK_BACKEND=kms selected, but no KEK provider is wired (FD-14); "
                "refusing to start rather than encrypt under a local key"
            )
        return injected
    raise KekConfigurationError(
        f"unknown TALEEM_DATA_KEK_BACKEND {backend!r} (expected one of {', '.join(KEK_BACKENDS)})"
    )


def kek_provider_from_settings(
    settings: Settings, *, injected: KekProvider | None = None
) -> KekProvider:
    return build_kek_provider(
        backend=settings.data_kek_backend,
        kek_hex=settings.data_kek_hex,
        kek_id=settings.data_kek_id,
        production=settings.is_production,
        injected=injected,
    )


# ------------------------------------------------------------------------------- data-key store


@dataclass(frozen=True)
class WrappedKey:
    """One subject's data key, as stored: wrapped by the KEK named ``kek_id``."""

    key_id: str
    subject_ref: str
    kek_id: str
    wrapped: bytes
    created_at: float


class DataKeyStore(Protocol):
    """Persistence for wrapped data keys, inside the caller's session (one transaction)."""

    def for_subject(self, session: Session, subject_ref: str) -> WrappedKey | None: ...

    def by_id(self, session: Session, key_id: str) -> WrappedKey | None: ...

    def insert_if_absent(self, session: Session, key: WrappedKey) -> None: ...

    def delete_subject(self, session: Session, subject_ref: str) -> int: ...


# ----------------------------------------------------------------------------- ciphertext codec


def field_context(table: str, column: str, row_id: str) -> bytes:
    """The associated data binding a ciphertext to one table, column and row."""
    return f"taleem/field/v1|{table}|{column}|{row_id}".encode()


def _key_context(key_id: str, subject_ref: str) -> bytes:
    return f"taleem/data-key/v1|{key_id}|{subject_ref}".encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass(frozen=True)
class Sealed:
    """A parsed ``ev1`` ciphertext."""

    key_id: str
    nonce: bytes
    ciphertext: bytes

    def encode(self) -> str:
        return f"{ENVELOPE_VERSION}:{self.key_id}:{_b64(self.nonce)}:{_b64(self.ciphertext)}"

    @classmethod
    def parse(cls, value: object) -> Sealed | None:
        """The parsed ciphertext, or None when ``value`` is not one (legacy plaintext)."""
        if not isinstance(value, str) or not value.startswith(ENVELOPE_VERSION + ":"):
            return None
        parts = value.split(":")
        if len(parts) != 4 or not _KEY_ID.match(parts[1]):
            return None
        try:
            nonce, ciphertext = _unb64(parts[2]), _unb64(parts[3])
        except (binascii.Error, ValueError):
            return None
        if len(nonce) != _NONCE_BYTES or len(ciphertext) < 16:
            return None
        return cls(parts[1], nonce, ciphertext)


def is_sealed(value: object) -> bool:
    return Sealed.parse(value) is not None


def is_blind_index(value: object) -> bool:
    """A stored blind index (64 lowercase hex). No plaintext lookup key is ever that shape: names
    are at most 60 characters."""
    return isinstance(value, str) and bool(_BLIND_INDEX.match(value))


# ---------------------------------------------------------------------------------- the cipher

_CACHE_KEY = "taleem.envelope.data_keys"


class FieldCipher:
    """Seals and opens sensitive fields under per-subject data keys; shreds a subject's key.

    Every method takes the caller's SQLAlchemy session, so a new data key commits (or rolls back)
    with the row it protects. Unwrapped data keys are cached in ``session.info`` only — never
    across sessions — and a subject's key is always re-read from the store before sealing, so a
    key that was rolled back or shredded is never used to write.
    """

    def __init__(
        self, kek: KekProvider, store: DataKeyStore, clock: Callable[[], float] = time.time
    ) -> None:
        self._kek = kek
        self._store = store
        self._now = clock

    @property
    def kek_id(self) -> str:
        return self._kek.kek_id

    # -- keys -----------------------------------------------------------------------------

    @staticmethod
    def _cache(session: Session) -> dict[str, bytes]:
        cache = session.info.get(_CACHE_KEY)
        if cache is None:
            cache = {}
            session.info[_CACHE_KEY] = cache
        return cache

    def _unwrap(self, session: Session, key: WrappedKey) -> bytes:
        cache = self._cache(session)
        cached = cache.get(key.key_id)
        if cached is not None:
            return cached
        if key.kek_id != self._kek.kek_id:
            registry().inc("taleem_envelope_errors_total", kind="kek_mismatch")
            raise EnvelopeError(
                f"data key is wrapped by KEK {key.kek_id!r}, but this process holds "
                f"{self._kek.kek_id!r}"
            )
        data_key = self._kek.unwrap(key.wrapped, _key_context(key.key_id, key.subject_ref))
        if len(data_key) != _KEY_BYTES:
            raise EnvelopeError("an unwrapped data key has the wrong length")
        cache[key.key_id] = data_key
        return data_key

    def _subject_key(
        self, session: Session, subject_ref: str, *, create: bool
    ) -> WrappedKey | None:
        stored = self._store.for_subject(session, subject_ref)
        if stored is not None or not create:
            return stored
        data_key = AESGCM.generate_key(bit_length=256)
        key_id = secrets.token_hex(16)
        candidate = WrappedKey(
            key_id=key_id,
            subject_ref=subject_ref,
            kek_id=self._kek.kek_id,
            wrapped=self._kek.wrap(data_key, _key_context(key_id, subject_ref)),
            created_at=self._now(),
        )
        # A concurrent first write for the same subject inserts nothing here and reads the winner.
        self._store.insert_if_absent(session, candidate)
        stored = self._store.for_subject(session, subject_ref)
        if stored is None:  # pragma: no cover - the insert or the winner must be visible
            raise EnvelopeError("a data key could not be created")
        if stored.key_id == key_id:
            self._cache(session)[key_id] = data_key
        return stored

    def has_key(self, session: Session, subject_ref: str) -> bool:
        return self._store.for_subject(session, subject_ref) is not None

    def ensure_key(self, session: Session, subject_ref: str) -> None:
        """Create the subject's data key now (registration), so later writes only read it."""
        self._subject_key(session, subject_ref, create=True)

    # -- fields ---------------------------------------------------------------------------

    def seal(
        self,
        session: Session,
        *,
        subject_ref: str,
        table: str,
        column: str,
        row_id: str,
        plaintext: str,
    ) -> str:
        """``plaintext`` encrypted under ``subject_ref``'s data key, bound to the row.

        The empty string stays empty: it carries nothing, and the column defaults rely on it.
        """
        if plaintext == "":
            return ""
        if not subject_ref:
            raise EnvelopeError(f"no subject for {table}.{column}")
        key = self._subject_key(session, subject_ref, create=True)
        if key is None:  # pragma: no cover - create=True always yields a key
            raise EnvelopeError("no data key")
        data_key = self._unwrap(session, key)
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = AESGCM(data_key).encrypt(
            nonce, plaintext.encode("utf-8"), field_context(table, column, row_id)
        )
        return Sealed(key.key_id, nonce, ciphertext).encode()

    def seal_optional(
        self,
        session: Session,
        *,
        subject_ref: str,
        table: str,
        column: str,
        row_id: str,
        plaintext: str | None,
    ) -> str | None:
        if plaintext is None:
            return None
        return self.seal(
            session,
            subject_ref=subject_ref,
            table=table,
            column=column,
            row_id=row_id,
            plaintext=plaintext,
        )

    def open(self, session: Session, *, table: str, column: str, row_id: str, stored: str) -> str:
        """The plaintext of a stored value (a not-yet-backfilled plaintext value is returned as it
        is). Raises ``DataKeyMissingError`` once the subject is crypto-shredded."""
        sealed = Sealed.parse(stored)
        if sealed is None:
            return stored
        data_key = self._cache(session).get(sealed.key_id)
        if data_key is None:
            key = self._store.by_id(session, sealed.key_id)
            if key is None:
                registry().inc("taleem_envelope_errors_total", kind="key_missing")
                raise DataKeyMissingError(
                    f"{table}.{column}: its data key no longer exists (crypto-shredded)"
                )
            data_key = self._unwrap(session, key)
        try:
            raw = AESGCM(data_key).decrypt(
                sealed.nonce, sealed.ciphertext, field_context(table, column, row_id)
            )
        except InvalidTag:
            registry().inc("taleem_envelope_errors_total", kind="invalid_tag")
            raise EnvelopeError(
                f"{table}.{column}: ciphertext does not authenticate for this row"
            ) from None
        return raw.decode("utf-8")

    def open_optional(
        self, session: Session, *, table: str, column: str, row_id: str, stored: str | None
    ) -> str | None:
        if stored is None:
            return None
        return self.open(session, table=table, column=column, row_id=row_id, stored=stored)

    # -- blind indexes --------------------------------------------------------------------

    def blind_index(
        self, session: Session, purpose: str, value: str, *, create: bool = True
    ) -> str | None:
        """HMAC-SHA-256 of ``value`` for ``purpose`` under the blind-index key, as 64 hex.

        With ``create=False`` (a read path) and no index key yet, returns None: nothing can carry
        an index before the key exists, so the caller looks up legacy plaintext only.
        """
        key = self._subject_key(session, BLIND_INDEX_SUBJECT, create=create)
        if key is None:
            return None
        index_key = self._unwrap(session, key)
        message = f"taleem/blind-index/v1|{purpose}|{value}".encode()
        return hmac.new(index_key, message, hashlib.sha256).hexdigest()

    # -- crypto-shred ---------------------------------------------------------------------

    def shred(self, session: Session, subject_ref: str) -> int:
        """Delete ``subject_ref``'s wrapped data key (in the caller's transaction). Every
        ciphertext under it, wherever a copy exists, becomes undecryptable once this commits."""
        if subject_ref == BLIND_INDEX_SUBJECT or not subject_ref:
            raise ValueError("refusing to shred the blind-index key or an empty subject")
        stored = self._store.for_subject(session, subject_ref)
        if stored is not None:
            self._cache(session).pop(stored.key_id, None)
        return self._store.delete_subject(session, subject_ref)


# --------------------------------------------------------------------- the process's field cipher

_lock = threading.Lock()
_installed: FieldCipher | None = None


def install_field_cipher(cipher: FieldCipher | None) -> None:
    """Set (or, with None, clear) the process's field cipher. ``create_app`` installs one built
    from settings; tests may install their own."""
    global _installed
    with _lock:
        _installed = cipher


def field_cipher() -> FieldCipher:
    """The process's field cipher. Without ``install_field_cipher`` (a tool or test that uses the
    repositories directly) one is built from the environment, with the same production refusal."""
    global _installed
    with _lock:
        if _installed is None:
            from ..contexts.identity.adapters.persistence.data_keys import SqlDataKeyStore
            from ..platform.config import Settings

            _installed = FieldCipher(kek_provider_from_settings(Settings()), SqlDataKeyStore())
        return _installed
