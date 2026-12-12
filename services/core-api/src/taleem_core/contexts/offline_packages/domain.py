"""Downloadable curriculum packages — pure domain (no I/O, no framework).

A **curriculum package** is everything a device needs to teach one (curriculum pack, grade,
subject, locale) with no network: every **published** lesson of that grade and subject that is
written in the locale, and the **registered, scan-clean** media those lessons reference (their
diagrams, and the recorded explanation audio for that locale). Drafts, lessons in review, flagged or
pending media, and unregistered refs never enter a package.

The package does not re-ship lesson content. Each lesson entry pins the lesson's own signed,
content-hashed offline package (``/v1/offline/packages/{lesson_id}``, learning context) by its
``content_hash``; each media entry pins the asset's bytes by SHA-256. The **package document** —
the sorted list of those pins — is hashed (``content_hash``), and the manifest signs
``package_id \\n version \\n content_hash`` with the same canonicalization-free payload and the same
signer as lesson packages. A device that verifies the signature and recomputes the document hash
has therefore authenticated every byte it will later fetch, item by item.

Versions are **release numbers** from an append-only ledger (``Release``): a new release is
recorded only when the document hash changes, so ``version`` increases monotonically and a device
can ask for a **delta** since the release it holds (``compute_delta``). The ``cpkg/`` prefix keeps
these signatures in a different namespace from lesson manifests (``pkg/…``): a signature over one
can never be replayed as the other.

Hashing matches the web client (``apps/web/lib/offline/sha256.ts`` ``canonicalJson``): sorted keys,
compact separators, ``ensure_ascii=False``, integers only.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

PACKAGE_PREFIX = "cpkg"
# Path segments: short, printable, no separators — they go into the signed payload, so a newline
# or a slash in one could forge a different package id.
_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
_LOCALE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?$")

AUDIO = "audio"
VISUAL_KINDS: frozenset[str] = frozenset({"svg", "diagram", "image"})
ROLE_DIAGRAM = "diagram"
ROLE_EXPLANATION_AUDIO = "explanation_audio"


class InvalidPackageKeyError(ValueError):
    """A pack / grade / subject / locale that cannot name a package."""


@dataclass(frozen=True)
class PackageKey:
    """What a device asks for: one subject of one grade of one pack, in one locale.

    ``cohort`` is the reader's audience cohort (``""`` = real learners). Demo lessons are visible
    only to demo accounts, so a demo reader's package is a different package with its own release
    history — never a version of the real one.
    """

    pack: str
    grade: str
    subject: str
    locale: str
    cohort: str = ""

    def __post_init__(self) -> None:
        for name in ("pack", "grade", "subject"):
            if not _SEGMENT.fullmatch(getattr(self, name)):
                raise InvalidPackageKeyError(f"invalid {name}")
        if not _LOCALE.fullmatch(self.locale):
            raise InvalidPackageKeyError("invalid locale")
        if self.cohort and not _SEGMENT.fullmatch(self.cohort):
            raise InvalidPackageKeyError("invalid cohort")

    @property
    def package_id(self) -> str:
        base = f"{PACKAGE_PREFIX}/{self.pack}/{self.grade}/{self.subject}/{self.locale}"
        return f"{base}~{self.cohort}" if self.cohort else base


@dataclass(frozen=True)
class LessonEntry:
    """A published lesson, pinned by the content hash of its own signed offline package."""

    lesson_id: str
    package_id: str  # the lesson's own offline package pointer (``pkg/…``)
    content_hash: str
    bytes: int
    objective_code: str
    lesson_version: int | None = None

    @property
    def key(self) -> str:
        return f"lesson:{self.lesson_id}"

    def hashed(self) -> dict[str, object]:
        return {
            "lesson_id": self.lesson_id,
            "package_id": self.package_id,
            "content_hash": self.content_hash,
            "bytes": self.bytes,
            "objective_code": self.objective_code,
            "lesson_version": self.lesson_version,
        }


@dataclass(frozen=True)
class MediaEntry:
    """A registered, scan-clean asset, pinned by the SHA-256 of its bytes.

    ``alt_text`` is the asset's text alternative in the package locale — child-facing, so it is
    inside the hashed document like everything else the device renders.
    """

    asset_id: str
    kind: str  # svg | diagram | image | audio
    role: str  # diagram | explanation_audio
    mime: str
    sha256: str
    bytes: int
    alt_text: str = ""
    lesson_ids: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return f"media:{self.asset_id}"

    @property
    def audio(self) -> bool:
        return self.kind == AUDIO

    def hashed(self) -> dict[str, object]:
        return {
            "asset_id": self.asset_id,
            "kind": self.kind,
            "role": self.role,
            "mime": self.mime,
            "sha256": self.sha256,
            "bytes": self.bytes,
            "alt_text": self.alt_text,
            "lesson_ids": sorted(self.lesson_ids),
        }


def canonical_json(value: object) -> str:
    """Deterministic serialization (sorted keys, compact separators) — the web client mirrors it."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def package_document(
    key: PackageKey, lessons: Iterable[LessonEntry], media: Iterable[MediaEntry]
) -> dict[str, object]:
    """The hashed document: the package id and every pin, in a stable order."""
    return {
        "package_id": key.package_id,
        "lessons": [e.hashed() for e in sorted(lessons, key=lambda e: e.lesson_id)],
        "media": [e.hashed() for e in sorted(media, key=lambda e: e.asset_id)],
    }


def document_hash(document: Mapping[str, object]) -> str:
    return hashlib.sha256(canonical_json(document).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Totals:
    """Sizes for a low-bandwidth decision before anything is downloaded.

    ``lite_bytes`` is the package without recorded audio (diagrams kept): the default on a
    ``Save-Data`` connection, since audio dominates the size of a lesson.
    """

    lesson_count: int
    media_count: int
    lesson_bytes: int
    visual_bytes: int
    audio_bytes: int

    @property
    def media_bytes(self) -> int:
        return self.visual_bytes + self.audio_bytes

    @property
    def total_bytes(self) -> int:
        return self.lesson_bytes + self.media_bytes

    @property
    def lite_bytes(self) -> int:
        return self.lesson_bytes + self.visual_bytes

    def to_dict(self) -> dict[str, int]:
        return {
            "lesson_count": self.lesson_count,
            "media_count": self.media_count,
            "lesson_bytes": self.lesson_bytes,
            "visual_bytes": self.visual_bytes,
            "audio_bytes": self.audio_bytes,
            "media_bytes": self.media_bytes,
            "total_bytes": self.total_bytes,
            "lite_bytes": self.lite_bytes,
        }


def totals(lessons: Iterable[LessonEntry], media: Iterable[MediaEntry]) -> Totals:
    lesson_list = list(lessons)
    media_list = list(media)
    return Totals(
        lesson_count=len(lesson_list),
        media_count=len(media_list),
        lesson_bytes=sum(e.bytes for e in lesson_list),
        visual_bytes=sum(e.bytes for e in media_list if not e.audio),
        audio_bytes=sum(e.bytes for e in media_list if e.audio),
    )


def entry_index(
    lessons: Iterable[LessonEntry], media: Iterable[MediaEntry]
) -> dict[str, tuple[str, int]]:
    """``{entry key: (digest, bytes)}`` — what a release remembers, and what deltas compare."""
    index: dict[str, tuple[str, int]] = {}
    for lesson in lessons:
        index[lesson.key] = (lesson.content_hash, lesson.bytes)
    for asset in media:
        # A media entry's metadata (alt text, the lessons using it) is part of what the device
        # holds, so a change there is a change of the entry even when the bytes are the same.
        index[asset.key] = (f"{asset.sha256}:{document_hash(asset.hashed())}", asset.bytes)
    return index


@dataclass(frozen=True)
class Release:
    """One recorded state of a package (append-only ledger row)."""

    package_id: str
    release_no: int
    content_hash: str
    entries: Mapping[str, tuple[str, int]]


@dataclass(frozen=True)
class Delta:
    """What changed since release ``since``: entry keys (``lesson:…`` / ``media:…``)."""

    since: int
    added: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    bytes: int = 0  # bytes to fetch: added + changed

    @property
    def empty(self) -> bool:
        return not (self.added or self.changed or self.removed)

    def to_dict(self) -> dict[str, object]:
        return {
            "since": self.since,
            "added": list(self.added),
            "changed": list(self.changed),
            "removed": list(self.removed),
            "bytes": self.bytes,
        }


def compute_delta(old: Release, current: Mapping[str, tuple[str, int]]) -> Delta:
    """Deterministic, sorted difference between a recorded release and the current entries."""
    added = sorted(k for k in current if k not in old.entries)
    removed = sorted(k for k in old.entries if k not in current)
    changed = sorted(k for k in current if k in old.entries and old.entries[k][0] != current[k][0])
    size = sum(current[k][1] for k in (*added, *changed))
    return Delta(
        since=old.release_no,
        added=tuple(added),
        changed=tuple(changed),
        removed=tuple(removed),
        bytes=size,
    )


def signing_payload(package_id: str, version: str, content_hash: str) -> bytes:
    """Identical in form to the lesson-package payload (``learning.domain.offline_package``)."""
    return f"{package_id}\n{version}\n{content_hash}".encode()


@dataclass(frozen=True)
class CurriculumManifest:
    """The signed descriptor of one release of a curriculum package (no child data)."""

    key: PackageKey
    release_no: int
    content_hash: str
    lessons: tuple[LessonEntry, ...]
    media: tuple[MediaEntry, ...]
    created_at_ms: int
    signature: str = ""
    signing_key_id: str = ""
    # Refs the lessons name that are not shipped: unregistered, pending or flagged assets. A count
    # only — the device never learns which asset was refused or why.
    excluded_media: int = 0
    delta: Delta | None = None
    # Descriptive, unsigned: the subject's name for a chooser screen.
    subject_title: Mapping[str, str] = field(default_factory=dict)

    @property
    def version(self) -> str:
        return str(self.release_no)

    @property
    def package_id(self) -> str:
        return self.key.package_id

    def to_dict(self) -> dict[str, object]:
        return {
            "package_id": self.package_id,
            "pack": self.key.pack,
            "grade": self.key.grade,
            "subject": self.key.subject,
            "locale": self.key.locale,
            "subject_title": dict(self.subject_title),
            "version": self.version,
            "release": self.release_no,
            "content_hash": self.content_hash,
            "lessons": [
                e.hashed() for e in sorted(self.lessons, key=lambda entry: entry.lesson_id)
            ],
            "media": [e.hashed() for e in sorted(self.media, key=lambda entry: entry.asset_id)],
            "totals": totals(self.lessons, self.media).to_dict(),
            "excluded_media": self.excluded_media,
            "created_at_ms": self.created_at_ms,
            "signature": self.signature,
            "signing_key_id": self.signing_key_id,
            "delta": self.delta.to_dict() if self.delta is not None else None,
        }
