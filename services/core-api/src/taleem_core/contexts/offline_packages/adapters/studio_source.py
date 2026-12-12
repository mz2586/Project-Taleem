"""``CurriculumSource`` over the Curriculum Studio store (the integration seam, read-only).

Published lessons only — the same rule as the learning read model: ``workflow.state`` is
``published`` and the lesson's audience is visible to the current reader's cohort
(DEMO_COHORT_CONTRACT §3). Media rows are read from the registry (``media_asset``) whatever their
scan status; the service ships ``clean`` ones only, and bytes are served for clean assets only
(``SqlMediaRegistry.content``).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session, sessionmaker

from ....platform.cohort import current_reader_cohort, visible_to
from ...curriculum_studio.adapters.persistence import SqlMediaRegistry
from ...curriculum_studio.adapters.persistence import unit_of_work as cs_unit_of_work
from ...curriculum_studio.adapters.persistence.models import MediaAssetRow, SubjectRow
from ..application import MediaAsset, PublishedLesson


def _uuid(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


class StudioCurriculumSource:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def published_lessons(self) -> list[PublishedLesson]:
        cohort = current_reader_cohort()
        with cs_unit_of_work(self._sf) as uow:
            lessons = uow.lessons.all()
        out: list[PublishedLesson] = []
        for lesson in lessons:
            if lesson.workflow.state.value != "published":
                continue
            if not visible_to(lesson.metadata.audience, cohort):
                continue
            out.append(
                PublishedLesson(
                    lesson_id=lesson.lesson_id,
                    pack=lesson.metadata.curriculum_pack,
                    grade=lesson.metadata.grade_key,
                    subject=lesson.metadata.subject_key,
                    locales=tuple(dict.fromkeys(str(loc) for loc in lesson.metadata.languages)),
                    visual_refs=tuple(m.media_id.strip() for m in lesson.visual_concepts),
                    audio_refs={
                        str(loc): ref.strip()
                        for loc, ref in lesson.student_explanation.audio_ref.items()
                        if ref.strip()
                    },
                )
            )
        return out

    def media_assets(self, refs: Iterable[str]) -> dict[str, MediaAsset]:
        wanted = sorted({r for r in refs if r})
        if not wanted:
            return {}
        ids = {r: u for r in wanted if (u := _uuid(r)) is not None}
        with self._sf() as session:
            match: ColumnElement[bool] = MediaAssetRow.storage_key.in_(wanted)
            if ids:
                match = or_(match, MediaAssetRow.id.in_(sorted(set(ids.values()))))
            rows = session.execute(select(MediaAssetRow).where(match)).scalars().all()
        by_key = {row.storage_key: row for row in rows if row.storage_key}
        by_id = {str(row.id): row for row in rows}
        out: dict[str, MediaAsset] = {}
        for ref in wanted:
            row = by_key.get(ref) or (by_id.get(ids[ref]) if ref in ids else None)
            if row is None:
                continue
            out[ref] = MediaAsset(
                asset_id=str(row.id),
                kind=row.kind,
                mime=row.mime,
                sha256=row.content_hash,
                bytes=int(row.byte_size or 0),
                scan_status=row.scan_status,
                alt_text={str(k): str(v) for k, v in (row.alt_text or {}).items()},
            )
        return out

    def media_content(self, asset_id: str) -> tuple[str, bytes] | None:
        with self._sf() as session:
            return SqlMediaRegistry(session).content(asset_id)

    def subject_titles(self) -> dict[str, dict[str, str]]:
        titles: dict[str, dict[str, str]] = {}
        with self._sf() as session:
            for key, names in session.execute(
                select(SubjectRow.subject_key, SubjectRow.titles).order_by(SubjectRow.id)
            ):
                if key in titles or not isinstance(names, dict):
                    continue
                titles[str(key)] = {
                    str(k): v
                    for k, v in names.items()
                    if isinstance(v, str) and v and not str(k).startswith("_")
                }
        return titles
