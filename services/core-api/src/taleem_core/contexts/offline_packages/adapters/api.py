"""FastAPI router for downloadable curriculum packages (``/v1/offline/curriculum``).

Curriculum content (C0, no child data). Every route is authenticated and authorized to read
``learning.knowledge`` — the grant learners and mentors already hold for lesson packages (no new
PDP rule) — and is mounted behind the live learner-permission gate like the other offline routes.

Media bytes support resumable, chunked downloads two ways: ``?offset=&length=`` (what the web
client uses: it needs no CORS preflight) and a single ``Range: bytes=a-b`` header (206 +
``Content-Range``). Every response carries the asset's SHA-256 as its strong ``ETag`` so a client
can verify the reassembled bytes against the signed manifest.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Response

from ....auth.dependencies import authorize
from ....auth.jwt_verifier import Claims
from ....platform.errors import Problem
from ..application import CurriculumPackageService
from ..domain import InvalidPackageKeyError

MAX_CHUNK = 1_048_576  # one chunk is at most 1 MiB
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _span(
    size: int, offset: int | None, length: int | None, range_header: str | None
) -> tuple[int, int, bool]:
    """(start, end exclusive, partial?) of the requested bytes; Problem 416 when unsatisfiable."""
    if offset is not None or length is not None:
        start = offset or 0
        count = length if length is not None else size - start
        if start < 0 or count <= 0 or start >= size:
            raise Problem(416, "RANGE_NOT_SATISFIABLE", "Requested range not satisfiable")
        end = min(size, start + min(count, MAX_CHUNK))
        return start, end, (start, end) != (0, size)
    if range_header:
        m = _RANGE.match(range_header.strip())
        if m is None or (not m.group(1) and not m.group(2)):
            raise Problem(416, "RANGE_NOT_SATISFIABLE", "Only one byte range is supported")
        if m.group(1):
            start = int(m.group(1))
            end = int(m.group(2)) + 1 if m.group(2) else size
        else:  # suffix range: the last N bytes
            start = max(0, size - int(m.group(2)))
            end = size
        end = min(end, size, start + MAX_CHUNK)
        if start >= size or end <= start:
            raise Problem(416, "RANGE_NOT_SATISFIABLE", "Requested range not satisfiable")
        return start, end, True
    return 0, size, False


def build_curriculum_package_router(
    service: CurriculumPackageService, claims_dependency: Callable[..., Claims]
) -> APIRouter:
    router = APIRouter(prefix="/v1/offline/curriculum", tags=["offline"])

    @router.get("")
    def index(claims: Claims = Depends(claims_dependency)) -> dict[str, Any]:
        """Every downloadable (pack, grade, subject, locale) package with its sizes."""
        authorize(claims, "read", "learning.knowledge")
        return service.index()

    @router.get("/lesson-media")
    def lesson_media(
        lesson_id: str | None = Query(default=None, min_length=1, max_length=200),
        objective_code: str | None = Query(default=None, min_length=1, max_length=200),
        locale: str | None = Query(default=None, pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$"),
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        """The media one published lesson ships (as its package lists them), to play online."""
        authorize(claims, "read", "learning.knowledge")
        if lesson_id is None and objective_code is None:
            raise Problem(422, "LESSON_REQUIRED", "Give lesson_id or objective_code")
        found = service.lesson_media(
            lesson_id=lesson_id, objective_code=objective_code, locale=locale
        )
        if found is None:
            raise Problem(404, "LESSON_NOT_FOUND", "No published lesson with packaged media")
        return found

    @router.get("/media/{asset_id}")
    def media(
        asset_id: str,
        offset: int | None = Query(default=None, ge=0),
        length: int | None = Query(default=None, ge=1),
        range_header: str | None = Header(default=None, alias="Range"),
        claims: Claims = Depends(claims_dependency),
    ) -> Response:
        """Bytes of a clean asset that a published lesson ships (404 otherwise), chunkable."""
        authorize(claims, "read", "learning.knowledge")
        found = service.media(asset_id)
        if found is None:
            raise Problem(404, "MEDIA_NOT_FOUND", "No published media with this id")
        mime, data, sha256 = found
        start, end, partial = _span(len(data), offset, length, range_header)
        headers = {
            "ETag": f'"{sha256}"',
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=31536000, immutable",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
        }
        if partial:
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{len(data)}"
        return Response(
            content=data[start:end],
            media_type=mime,
            status_code=206 if partial else 200,
            headers=headers,
        )

    @router.get("/{pack}/{grade}/{subject}/{locale}")
    def manifest(
        pack: str,
        grade: str,
        subject: str,
        locale: str,
        since: int | None = Query(default=None, ge=0),
        claims: Claims = Depends(claims_dependency),
    ) -> dict[str, Any]:
        """The signed manifest of the package's current release (+ a delta since ``since``)."""
        authorize(claims, "read", "learning.knowledge")
        try:
            found = service.manifest(pack, grade, subject, locale, since=since)
        except InvalidPackageKeyError as exc:
            raise Problem(404, "PACKAGE_NOT_FOUND", "No such curriculum package", str(exc)) from exc
        if found is None:
            raise Problem(404, "PACKAGE_NOT_FOUND", "No published lessons in this package")
        return found.to_dict()

    return router
