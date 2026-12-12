"""The release ledger table (alembic ``0029_offline_packages``) and its SQL adapter.

``curriculum_studio.offline_package_release`` is derived from published curriculum: a package id,
a release number, the package document's hash and the ``{entry key: [digest, bytes]}`` index the
delta is computed from. Curriculum content only — no learner ref, no child data — so it lives in
the curriculum schema, on the curriculum metadata (created by ``create_all`` on SQLite like every
curriculum table), and is exempt from learner export and erasure (privacy ``coverage.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, Integer, Text, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from ...curriculum_studio.adapters.persistence.base import SCHEMA, Base, JsonType
from ..domain import Release

KEEP_RELEASES = 50  # per package; a device holding an older release gets a full (non-delta) plan


class OfflinePackageReleaseRow(Base):
    """One recorded release of a curriculum package (append-only; pruned past ``KEEP_RELEASES``)."""

    __tablename__ = "offline_package_release"
    __table_args__ = ({"schema": SCHEMA},)

    package_id: Mapped[str] = mapped_column(Text, primary_key=True)
    release_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    entries: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


def _release(row: OfflinePackageReleaseRow) -> Release:
    entries: dict[str, tuple[str, int]] = {}
    for key, value in (row.entries or {}).items():
        if isinstance(value, list | tuple) and len(value) == 2:
            entries[str(key)] = (str(value[0]), int(value[1]))
    return Release(row.package_id, row.release_no, row.content_hash, entries)


class SqlReleaseLedger:
    """``ReleaseLedger`` over the curriculum database. Concurrent writers of the same package
    race on the primary key; the loser re-reads and adopts the winner's release."""

    def __init__(self, session_factory: sessionmaker[Session], keep: int = KEEP_RELEASES) -> None:
        self._sf = session_factory
        self._keep = keep

    @staticmethod
    def _latest(session: Session, package_id: str) -> OfflinePackageReleaseRow | None:
        return session.execute(
            select(OfflinePackageReleaseRow)
            .where(OfflinePackageReleaseRow.package_id == package_id)
            .order_by(OfflinePackageReleaseRow.release_no.desc())
            .limit(1)
        ).scalar_one_or_none()

    def latest(self, package_id: str) -> Release | None:
        with self._sf() as session:
            row = self._latest(session, package_id)
            return _release(row) if row is not None else None

    def get(self, package_id: str, release_no: int) -> Release | None:
        with self._sf() as session:
            row = session.get(OfflinePackageReleaseRow, (package_id, release_no))
            return _release(row) if row is not None else None

    def record(
        self, package_id: str, content_hash: str, entries: Mapping[str, tuple[str, int]]
    ) -> Release:
        for _ in range(3):
            with self._sf() as session:
                latest = self._latest(session, package_id)
                if latest is not None and latest.content_hash == content_hash:
                    return _release(latest)
                number = latest.release_no + 1 if latest is not None else 1
                session.add(
                    OfflinePackageReleaseRow(
                        package_id=package_id,
                        release_no=number,
                        content_hash=content_hash,
                        entries={k: [v[0], v[1]] for k, v in entries.items()},
                        created_at=datetime.now(UTC),
                    )
                )
                try:
                    session.flush()
                    session.execute(
                        delete(OfflinePackageReleaseRow).where(
                            OfflinePackageReleaseRow.package_id == package_id,
                            OfflinePackageReleaseRow.release_no <= number - self._keep,
                        )
                    )
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    continue  # another writer recorded this number first: re-read and decide
                return Release(package_id, number, content_hash, dict(entries))
        latest_release = self.latest(package_id)
        if latest_release is None:  # pragma: no cover - three lost races and then nothing stored
            raise RuntimeError("could not record a package release")
        return latest_release
