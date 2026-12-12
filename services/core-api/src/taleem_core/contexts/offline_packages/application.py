"""Curriculum package service — composes published lessons, their media and the release ledger.

Ports (implemented in ``adapters``):

* ``CurriculumSource`` — the **published** lessons the current reader may see (drafts and lessons
  in review never appear; demo lessons only for demo readers), the media registry rows their refs
  name, and the bytes of a clean asset.
* ``lesson_manifests`` — the signed per-lesson manifests of the learning context's
  ``OfflinePackageService`` (a callable, so this module reuses that cache and never re-derives
  lesson content or its hash).
* ``ReleaseLedger`` — the append-only release history that gives packages monotonic versions and
  makes ``since``-deltas possible.

Signing goes through the existing ``PackageSigner`` port (the same adapter and key as lesson
packages; the development seed is refused in production by ``platform.config``).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from ...platform.cohort import current_reader_cohort
from ..learning.domain.offline_package import PackageSigner
from .domain import (
    AUDIO,
    ROLE_DIAGRAM,
    ROLE_EXPLANATION_AUDIO,
    VISUAL_KINDS,
    CurriculumManifest,
    Delta,
    LessonEntry,
    MediaEntry,
    PackageKey,
    Release,
    compute_delta,
    document_hash,
    entry_index,
    package_document,
    signing_payload,
    totals,
)

CLEAN = "clean"


@dataclass(frozen=True)
class PublishedLesson:
    """What packaging needs to know about one published lesson (no content, no answers)."""

    lesson_id: str
    pack: str
    grade: str
    subject: str
    locales: tuple[str, ...]
    visual_refs: tuple[str, ...] = ()
    audio_refs: Mapping[str, str] = field(default_factory=dict)  # locale -> media ref


@dataclass(frozen=True)
class MediaAsset:
    """A media registry row, whatever its scan status (the service decides what ships)."""

    asset_id: str
    kind: str
    mime: str
    sha256: str
    bytes: int
    scan_status: str
    alt_text: Mapping[str, str] = field(default_factory=dict)


class CurriculumSource(Protocol):
    def published_lessons(self) -> list[PublishedLesson]: ...

    def media_assets(self, refs: Iterable[str]) -> dict[str, MediaAsset]:
        """``{ref: asset}`` for every ref naming a registered asset (by storage key or id)."""
        ...

    def media_content(self, asset_id: str) -> tuple[str, bytes] | None:
        """(mime, bytes) of a **clean** asset; None otherwise."""
        ...

    def subject_titles(self) -> dict[str, dict[str, str]]: ...


class ReleaseLedger(Protocol):
    def latest(self, package_id: str) -> Release | None: ...

    def get(self, package_id: str, release_no: int) -> Release | None: ...

    def record(
        self, package_id: str, content_hash: str, entries: Mapping[str, tuple[str, int]]
    ) -> Release:
        """The latest release if it already has ``content_hash``; else append the next one."""
        ...


class InMemoryReleaseLedger:
    """Process-local ledger (tests; a deployment without a database)."""

    def __init__(self, keep: int = 50) -> None:
        self._releases: dict[str, list[Release]] = {}
        self._keep = keep
        self._lock = threading.Lock()

    def latest(self, package_id: str) -> Release | None:
        with self._lock:
            history = self._releases.get(package_id)
            return history[-1] if history else None

    def get(self, package_id: str, release_no: int) -> Release | None:
        with self._lock:
            for release in self._releases.get(package_id, []):
                if release.release_no == release_no:
                    return release
        return None

    def record(
        self, package_id: str, content_hash: str, entries: Mapping[str, tuple[str, int]]
    ) -> Release:
        with self._lock:
            history = self._releases.setdefault(package_id, [])
            if history and history[-1].content_hash == content_hash:
                return history[-1]
            number = history[-1].release_no + 1 if history else 1
            release = Release(package_id, number, content_hash, dict(entries))
            history.append(release)
            del history[: max(0, len(history) - self._keep)]
            return release


@dataclass(frozen=True)
class _LessonPin:
    package_id: str
    content_hash: str
    bytes: int
    objective_code: str
    lesson_version: int | None


@dataclass(frozen=True)
class _Snapshot:
    lessons: list[PublishedLesson]
    pins: dict[str, _LessonPin]
    assets: dict[str, MediaAsset]


@dataclass(frozen=True)
class _Built:
    lessons: tuple[LessonEntry, ...]
    media: tuple[MediaEntry, ...]
    excluded: int


def _as_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _pins(manifests: Iterable[Mapping[str, object]]) -> dict[str, _LessonPin]:
    out: dict[str, _LessonPin] = {}
    for m in manifests:
        lesson_id = m.get("lesson_id")
        chash = m.get("content_hash")
        if not isinstance(lesson_id, str) or not isinstance(chash, str):
            continue
        out[lesson_id] = _LessonPin(
            package_id=str(m.get("package_id") or f"pkg/{lesson_id}"),
            content_hash=chash,
            bytes=_as_int(m.get("total_bytes")) or 0,
            objective_code=str(m.get("objective_code") or ""),
            lesson_version=_as_int(m.get("lesson_version")),
        )
    return out


class CurriculumPackageService:
    """Builds signed, versioned curriculum packages and serves their media."""

    def __init__(
        self,
        source: CurriculumSource,
        lesson_manifests: Callable[[], Iterable[Mapping[str, object]]],
        ledger: ReleaseLedger,
        now: Callable[[], float],
        signer: PackageSigner | None = None,
        cohort: Callable[[], str] = current_reader_cohort,
    ) -> None:
        self._source = source
        self._lesson_manifests = lesson_manifests
        self._ledger = ledger
        self._now = now
        self._signer = signer
        self._cohort = cohort
        self._signatures: dict[tuple[str, int, str, str, str], str] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ building blocks

    def _snapshot(self) -> _Snapshot:
        lessons = self._source.published_lessons()
        pins = _pins(self._lesson_manifests())
        refs: set[str] = set()
        for lesson in lessons:
            refs.update(r for r in lesson.visual_refs if r)
            refs.update(r for r in lesson.audio_refs.values() if r)
        return _Snapshot(lessons, pins, self._source.media_assets(sorted(refs)))

    def _members(self, snap: _Snapshot, key: PackageKey) -> list[PublishedLesson]:
        return [
            lesson
            for lesson in snap.lessons
            if lesson.pack == key.pack
            and lesson.grade == key.grade
            and lesson.subject == key.subject
            and key.locale in lesson.locales
            and lesson.lesson_id in snap.pins
        ]

    def _build(self, snap: _Snapshot, key: PackageKey) -> _Built | None:
        members = self._members(snap, key)
        if not members:
            return None
        entries: list[LessonEntry] = []
        media: dict[str, tuple[MediaAsset, str, set[str]]] = {}
        excluded: set[str] = set()

        def take(ref: str, lesson_id: str, audio: bool) -> None:
            asset = snap.assets.get(ref)
            kind_ok = asset is not None and (
                asset.kind == AUDIO if audio else asset.kind in VISUAL_KINDS
            )
            if asset is None or not kind_ok or asset.scan_status != CLEAN:
                excluded.add(ref)
                return
            role = ROLE_EXPLANATION_AUDIO if audio else ROLE_DIAGRAM
            media.setdefault(asset.asset_id, (asset, role, set()))[2].add(lesson_id)

        for lesson in sorted(members, key=lambda m: m.lesson_id):
            pin = snap.pins[lesson.lesson_id]
            entries.append(
                LessonEntry(
                    lesson_id=lesson.lesson_id,
                    package_id=pin.package_id,
                    content_hash=pin.content_hash,
                    bytes=pin.bytes,
                    objective_code=pin.objective_code,
                    lesson_version=pin.lesson_version,
                )
            )
            for ref in lesson.visual_refs:
                if ref:
                    take(ref, lesson.lesson_id, audio=False)
            audio_ref = lesson.audio_refs.get(key.locale, "")
            if audio_ref:
                take(audio_ref, lesson.lesson_id, audio=True)

        media_entries = tuple(
            MediaEntry(
                asset_id=asset.asset_id,
                kind=asset.kind,
                role=role,
                mime=asset.mime,
                sha256=asset.sha256,
                bytes=asset.bytes,
                alt_text="" if asset.kind == AUDIO else str(asset.alt_text.get(key.locale, "")),
                lesson_ids=tuple(sorted(users)),
            )
            for asset, role, users in sorted(media.values(), key=lambda v: v[0].asset_id)
        )
        return _Built(tuple(entries), media_entries, len(excluded))

    def _key(self, pack: str, grade: str, subject: str, locale: str) -> PackageKey:
        return PackageKey(pack, grade, subject, locale, self._cohort())

    def _sign(self, package_id: str, release: Release) -> tuple[str, str]:
        if self._signer is None:
            return "", ""
        cache_key = (
            package_id,
            release.release_no,
            release.content_hash,
            self._signer.key_id,
            self._signer.public_key_hex,
        )
        with self._lock:
            cached = self._signatures.get(cache_key)
        if cached is None:
            cached = self._signer.sign(
                signing_payload(package_id, str(release.release_no), release.content_hash)
            )
            with self._lock:
                if len(self._signatures) > 1024:
                    self._signatures.clear()
                self._signatures[cache_key] = cached
        return cached, self._signer.key_id

    # ------------------------------------------------------------------ queries

    def index(self) -> dict[str, object]:
        """Every package a device can download now, with sizes (no signature: a chooser list)."""
        snap = self._snapshot()
        titles = self._source.subject_titles()
        combos: set[tuple[str, str, str, str]] = set()
        for lesson in snap.lessons:
            if lesson.lesson_id not in snap.pins:
                continue
            for locale in lesson.locales:
                combos.add((lesson.pack, lesson.grade, lesson.subject, locale))
        packages: list[dict[str, object]] = []
        for pack, grade, subject, locale in sorted(combos):
            try:
                key = self._key(pack, grade, subject, locale)
            except ValueError:
                continue  # a key that cannot name a package (malformed stored metadata)
            built = self._build(snap, key)
            if built is None:
                continue
            chash = document_hash(package_document(key, built.lessons, built.media))
            latest = self._ledger.latest(key.package_id)
            packages.append(
                {
                    "package_id": key.package_id,
                    "pack": pack,
                    "grade": grade,
                    "subject": subject,
                    "locale": locale,
                    "subject_title": titles.get(subject, {}),
                    "content_hash": chash,
                    "release": (
                        latest.release_no
                        if latest is not None and latest.content_hash == chash
                        else None
                    ),
                    "totals": totals(built.lessons, built.media).to_dict(),
                }
            )
        return {"packages": packages}

    def manifest(
        self, pack: str, grade: str, subject: str, locale: str, since: int | None = None
    ) -> CurriculumManifest | None:
        """The signed manifest of the current release (recording a new one if content changed).

        ``since``: the release the device holds. The delta is empty when it is current, and
        ``None`` — download whatever is missing — when ``since`` is absent, unknown or pruned.
        """
        key = self._key(pack, grade, subject, locale)
        snap = self._snapshot()
        built = self._build(snap, key)
        if built is None:
            return None
        document = package_document(key, built.lessons, built.media)
        chash = document_hash(document)
        current = entry_index(built.lessons, built.media)
        release = self._ledger.record(key.package_id, chash, current)
        delta: Delta | None = None
        if since is not None and 0 < since <= release.release_no:
            old = (
                release if since == release.release_no else self._ledger.get(key.package_id, since)
            )
            if old is not None:
                delta = compute_delta(old, release.entries)
        signature, key_id = self._sign(key.package_id, release)
        return CurriculumManifest(
            key=key,
            release_no=release.release_no,
            content_hash=release.content_hash,
            lessons=built.lessons,
            media=built.media,
            created_at_ms=int(self._now() * 1000),
            signature=signature,
            signing_key_id=key_id,
            excluded_media=built.excluded,
            delta=delta,
            subject_title=self._source.subject_titles().get(subject, {}),
        )

    def lesson_media(
        self,
        *,
        lesson_id: str | None = None,
        objective_code: str | None = None,
        locale: str | None = None,
    ) -> dict[str, object] | None:
        """The media one published lesson ships — exactly the entries its curriculum package
        lists for it (clean, right kind, the locale's audio only), so a lesson player online can
        fetch what an installed package would hold. Found by lesson id, else by objective code;
        ``locale`` picks the audio / alt text (the lesson's first locale when it has no such one).
        None when no published, packaged lesson matches."""
        snap = self._snapshot()
        candidates = sorted(
            (lesson for lesson in snap.lessons if lesson.lesson_id in snap.pins),
            key=lambda lesson: lesson.lesson_id,
        )
        found = next(
            (
                lesson
                for lesson in candidates
                if (lesson_id is not None and lesson.lesson_id == lesson_id)
                or (
                    lesson_id is None
                    and objective_code is not None
                    and snap.pins[lesson.lesson_id].objective_code == objective_code
                )
            ),
            None,
        )
        if found is None or not found.locales:
            return None
        chosen = locale if locale in found.locales else found.locales[0]
        try:
            key = self._key(found.pack, found.grade, found.subject, chosen)
        except ValueError:
            return None
        built = self._build(snap, key)
        media = [
            entry.hashed()
            for entry in (built.media if built is not None else ())
            if found.lesson_id in entry.lesson_ids
        ]
        return {
            "lesson_id": found.lesson_id,
            "objective_code": snap.pins[found.lesson_id].objective_code,
            "locale": chosen,
            "media": media,
        }

    def media(self, asset_id: str) -> tuple[str, bytes, str] | None:
        """(mime, bytes, sha256) of an asset a published, visible lesson ships; None otherwise.

        Never an oracle for the registry: a clean asset that no published lesson references (a
        draft's diagram, an unused upload) is as absent as a flagged one.
        """
        snap = self._snapshot()
        shipped: dict[str, MediaAsset] = {}
        for lesson in snap.lessons:
            if lesson.lesson_id not in snap.pins:
                continue
            for ref, audio in [
                *((r, False) for r in lesson.visual_refs),
                *((r, True) for r in lesson.audio_refs.values()),
            ]:
                asset = snap.assets.get(ref)
                if asset is None or asset.scan_status != CLEAN:
                    continue
                if (asset.kind == AUDIO) != audio:
                    continue
                shipped[asset.asset_id] = asset
        asset = shipped.get(asset_id)
        if asset is None:
            return None
        content = self._source.media_content(asset_id)
        if content is None:
            return None
        return content[0], content[1], asset.sha256
