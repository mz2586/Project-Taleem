"""SQL unit of work for the records context (request-scoped session; rollback on error)."""

from __future__ import annotations

from types import TracebackType

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .....platform.concurrency import ConcurrencyConflictError
from .repository import SqlCardSignatureRepository, SqlDocumentRepository


class SqlRecordsUnitOfWork:
    documents: SqlDocumentRepository
    signatures: SqlCardSignatureRepository

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    def __enter__(self) -> SqlRecordsUnitOfWork:
        self._session = self._session_factory()
        self.documents = SqlDocumentRepository(self._session)
        self.signatures = SqlCardSignatureRepository(self._session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            if exc_type is not None and self._session is not None:
                self._session.rollback()
        finally:
            if self._session is not None:
                self._session.close()
                self._session = None

    def commit(self) -> None:
        if self._session is None:
            raise RuntimeError("unit of work is not active")
        try:
            self._session.commit()
        except IntegrityError as exc:
            # Two issues for one slot at once: the partial unique index lets one win.
            self._session.rollback()
            raise ConcurrencyConflictError(type(exc).__name__) from exc
