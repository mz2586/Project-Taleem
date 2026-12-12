"""Media-registry adapters: the audio and visual resolvers, the registry and the blob store.

A recorded-audio ref resolves iff the content-addressed media registry (``media_asset``) holds an
``audio`` asset stored under that key whose content scan is ``clean``. A diagram ref resolves the
same way for a visual kind (svg, diagram, image), by storage key or by asset id. Pending or flagged
assets do not count: the gate certifies media a child can actually be served.

``SqlMediaRegistry`` registers assets and keeps their bytes in ``media_blob`` (alembic 0024), the
default object store until FD-02 names an object-storage service.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ...domain.audio import SYNTHETIC_FIXTURE_AUDIO, AnyAudioResolver, AudioAssetResolver
from ...domain.media import (
    FIXTURE_VISUALS,
    VISUAL_KINDS,
    AnyVisualResolver,
    VisualAssetResolver,
)
from .models import MediaAssetRow, MediaBlobRow


class SqlMediaAudioResolver:
    def __init__(self, session: Session) -> None:
        self._session = session

    def exists(self, ref: str) -> bool:
        key = ref.strip()
        if not key:
            return False
        row = self._session.execute(
            select(MediaAssetRow.id)
            .where(
                MediaAssetRow.storage_key == key,
                MediaAssetRow.kind == "audio",
                MediaAssetRow.scan_status == "clean",
            )
            .limit(1)
        ).scalar_one_or_none()
        return row is not None


def studio_audio_resolver(registry: AudioAssetResolver, *, production: bool) -> AudioAssetResolver:
    """The composition root's audio policy.

    Production resolves against the media registry only; other environments also accept the
    synthetic dev/test fixture refs.
    """
    if production:
        return registry
    return AnyAudioResolver((registry, SYNTHETIC_FIXTURE_AUDIO))


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


class SqlMediaVisualResolver:
    """A diagram ref resolves iff it names a registered, clean visual asset (key or id)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def exists(self, ref: str) -> bool:
        key = ref.strip()
        if not key:
            return False
        match = MediaAssetRow.storage_key == key
        if _is_uuid(key):
            match = or_(match, MediaAssetRow.id == key)
        row = self._session.execute(
            select(MediaAssetRow.id)
            .where(
                match,
                MediaAssetRow.kind.in_(sorted(VISUAL_KINDS)),
                MediaAssetRow.scan_status == "clean",
            )
            .limit(1)
        ).scalar_one_or_none()
        return row is not None


def studio_visual_resolver(
    registry: VisualAssetResolver, *, production: bool
) -> VisualAssetResolver:
    """As ``studio_audio_resolver``: production resolves against the registry only."""
    if production:
        return registry
    return AnyVisualResolver((registry, FIXTURE_VISUALS))


def _asset_view(row: MediaAssetRow) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "storage_key": row.storage_key,
        "content_hash": row.content_hash,
        "mime": row.mime,
        "byte_size": row.byte_size,
        "license": row.license,
        "origin": row.origin,
        "scan_status": row.scan_status,
        "alt_text": dict(row.alt_text or {}),
    }


class SqlMediaRegistry:
    """Register lesson assets (metadata in ``media_asset``, bytes in ``media_blob``)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def find_by_hash(self, content_hash: str) -> dict[str, Any] | None:
        row = self._session.execute(
            select(MediaAssetRow).where(MediaAssetRow.content_hash == content_hash)
        ).scalar_one_or_none()
        return _asset_view(row) if row is not None else None

    def get(self, asset_id: str) -> dict[str, Any] | None:
        if not _is_uuid(asset_id):
            return None
        row = self._session.get(MediaAssetRow, asset_id)
        return _asset_view(row) if row is not None else None

    def add(self, asset: dict[str, Any], data: bytes) -> dict[str, Any]:
        row = MediaAssetRow(
            id=asset["id"],
            kind=asset["kind"],
            storage_key=asset["storage_key"],
            content_hash=asset["content_hash"],
            mime=asset["mime"],
            byte_size=len(data),
            license=asset["license"],
            origin=asset["origin"],
            scan_status=asset["scan_status"],
            alt_text=asset["alt_text"],
            created_at=datetime.now(UTC),
        )
        self._session.add(row)
        if self._session.get(MediaBlobRow, asset["storage_key"]) is None:
            self._session.add(MediaBlobRow(storage_key=asset["storage_key"], data=data))
        self._session.flush()
        return _asset_view(row)

    def content(self, asset_id: str) -> tuple[str, bytes] | None:
        """(mime, bytes) of a clean asset; None when absent or not clean."""
        if not _is_uuid(asset_id):
            return None
        row = self._session.get(MediaAssetRow, asset_id)
        if row is None or row.scan_status != "clean" or not row.storage_key:
            return None
        blob = self._session.get(MediaBlobRow, row.storage_key)
        return (row.mime, bytes(blob.data)) if blob is not None else None
