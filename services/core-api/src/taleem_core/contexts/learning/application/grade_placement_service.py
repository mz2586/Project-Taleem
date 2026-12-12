"""GradePlacementService — the diagnostic grade placement of a new learner, per subject.

Places a learner of any age at a grade and unit per subject from a short adaptive test over the
published lessons' assessment items (``domain.grade_placement``), and, when every subject is
placed, seeds the learner's path from it (``domain.placement_path``): the unit to start each
subject, and the prerequisite gaps to revisit first.

- **Grades come from the pack.** The grade order is ``PlacementCurriculum.grade_order(pack)``; the
  learner's enrolment grade only aims the first question (``declared_grade_key``).
- **Items.** Every published lesson's formative and practice items the runtime can play and score
  automatically, tagged with the grade, unit (the progression path's unit) and objective they
  come from. A tap-answered item (choose / order / match / sort) can be read aloud; a typed
  (``fill``) item is written only.
- **Early years.** ``mode=early_years`` asks only items that can be read aloud (or shown) and
  answered by tapping, with shorter limits — never a written test — and needs ``assisted=true``
  (a grown-up beside the child). The guardian may answer for the child with their own token; each
  answer records who gave it.
- **Persistence.** ``learning.grade_placement`` (migration 0030): the responses are the evidence
  (the item as asked, the server-side outcome, who answered — never an answer key); results and
  the path seed are written once, when the placement completes. At most one placement per learner
  is in progress; starting again after a completed one starts a fresh placement (the latest one is
  the learner's placement).

Answers are scored here against the published item; no response carries an answer key, and no
response says whether an answer was right.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.exc import IntegrityError

from ....platform import observability
from ....platform.errors import Problem, conflict, not_found
from ....platform.ids import uuid7
from ..adapters.persistence.uow import LearningUnitOfWork
from ..domain.curriculum_view import CHOOSE, FILL, ITEM_KINDS, ItemView
from ..domain.grade_placement import (
    PLACEMENT_PREFIX,
    CatConfig,
    Modality,
    Placement,
    PlacementItem,
    PlacementMode,
    PlacementRecord,
    RecordedResponse,
    RecordStatus,
    result_dict,
    subjects_in,
)
from ..domain.placement_path import seed_path
from ..domain.progression import GradePath, GradeScheme, grade_key_for
from ..domain.scorer import ANSWER_FIELD, Answer, answer_fits, evaluate
from ..domain.values import Outcome
from .concurrency import ConcurrencyConflictError, retry_on_conflict
from .ports import PlacementCurriculum

DEFAULT_PACK = "PK-NCP"
POOL_TTL_S = 30.0
POOL_CACHE_SIZE = 8
_TAP_KINDS = frozenset(k for k in ITEM_KINDS if k != FILL)


@dataclass
class _Pool:
    """Every askable placement item of a pack, with the published views to score them."""

    pack_id: str
    grade_order: tuple[str, ...]
    items: list[PlacementItem] = field(default_factory=list)
    views: dict[str, ItemView] = field(default_factory=dict)
    paths: dict[str, GradePath] = field(default_factory=dict)
    subject_titles: dict[str, dict[str, str]] = field(default_factory=dict)


def _modalities(item: ItemView) -> frozenset[Modality]:
    if item.kind in _TAP_KINDS:
        return frozenset({Modality.WRITTEN, Modality.ORAL})
    return frozenset({Modality.WRITTEN})


def _guess(item: ItemView) -> float:
    if item.kind == CHOOSE and item.options:
        return 1.0 / len(item.options)
    if item.kind == FILL:
        return 0.0
    n = max(1, item.left_count or len(item.options))
    return 1.0 / math.factorial(min(n, 6))


class GradePlacementService:
    def __init__(
        self,
        uow_factory: Callable[[], LearningUnitOfWork],
        curriculum: PlacementCurriculum,
        grade_of: Callable[[str], int | None],
        clock: Callable[[], float],
        config: CatConfig | None = None,
        default_pack: str = DEFAULT_PACK,
        grades: GradeScheme | None = None,
    ) -> None:
        self._uow = uow_factory
        self._curriculum = curriculum
        self._grade_of = grade_of
        self._now = clock
        self._cfg = config or CatConfig()
        self._default_pack = default_pack
        if grades is None:
            from ...curriculum_studio.domain.packs import default_registry

            grades = default_registry().get(default_pack)
            if grades is None:
                raise ValueError(f"unknown curriculum pack {default_pack}")
        self._grades: GradeScheme = grades
        self._cache: dict[tuple[object, ...], tuple[float, _Pool]] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------------------ content

    def _pool(self, pack_id: str) -> _Pool:
        """The pack's item pool. Building it reads every grade's path, so it is cached on the
        reader's published-lesson fingerprints (cohort-filtered: a changed, newly published or
        withdrawn lesson changes the key) for at most ``POOL_TTL_S`` (hierarchy edits)."""
        order = self._curriculum.grade_order(pack_id)
        if order is None:
            raise Problem(422, "UNKNOWN_PACK", "Unknown curriculum pack", f"no pack {pack_id!r}")
        fingerprints = getattr(self._curriculum, "published_fingerprints", None)
        if not callable(fingerprints):
            return self._build_pool(pack_id, tuple(order))
        key: tuple[object, ...] = (pack_id, tuple(order), tuple(fingerprints()))
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None and now - hit[0] < POOL_TTL_S:
                return hit[1]
        pool = self._build_pool(pack_id, tuple(order))
        with self._lock:
            if len(self._cache) >= POOL_CACHE_SIZE:
                self._cache.pop(min(self._cache, key=lambda k: self._cache[k][0]))
            self._cache[key] = (now, pool)
        return pool

    def _build_pool(self, pack_id: str, order: tuple[str, ...]) -> _Pool:
        pool = _Pool(pack_id=pack_id, grade_order=order)
        for grade_key in pool.grade_order:
            path = self._curriculum.grade_path(grade_key, pack_id)
            pool.paths[grade_key] = path
            for subject in path.subjects:
                pool.subject_titles.setdefault(subject.key, dict(subject.title))
                units = subject.units
                for index, unit in enumerate(units):
                    for lesson in unit.lessons:
                        view = lesson.view
                        for item in (*view.assessment_formative, *view.practice_items):
                            ref = item.item_ref
                            if not ref or ref in pool.views or item.kind not in ITEM_KINDS:
                                continue
                            if not item.playable:
                                continue
                            code = item.objective_code or (
                                lesson.objective_codes[0] if lesson.objective_codes else ""
                            )
                            pool.views[ref] = item
                            pool.items.append(
                                PlacementItem(
                                    item_ref=ref,
                                    subject_key=subject.key,
                                    grade_key=grade_key,
                                    unit_key=unit.unit_key,
                                    objective_code=code,
                                    unit_index=index,
                                    unit_count=len(units),
                                    modalities=_modalities(item),
                                    guess=_guess(item),
                                )
                            )
        return pool

    def _declared(self, student_ref: str, order: tuple[str, ...]) -> str | None:
        level = self._grade_of(student_ref)
        if level is None:
            return None
        key = grade_key_for(level, self._grades)
        return key if key in order else None

    # -------------------------------------------------------------------------------- reads

    def status(self, student_ref: str, pack_id: str | None = None) -> dict[str, Any]:
        with self._uow() as uow:
            record = uow.grade_placements.latest(student_ref)
        pack = record.pack_id if record is not None else (pack_id or self._default_pack)
        pool = self._pool(pack)
        if (
            record is not None
            and record.status is RecordStatus.IN_PROGRESS
            and record.fold(pool.grade_order, pool.items, self._cfg).done
        ):
            # Content changed under an open placement (its last questions were unpublished): it
            # is finished with the evidence it has.
            record = self._complete(record.placement_id, pool)
        return self._view(student_ref, record, pool)

    def _complete(self, placement_id: str, pool: _Pool) -> PlacementRecord | None:
        def _txn() -> PlacementRecord | None:
            with self._uow() as uow:
                record = uow.grade_placements.get(placement_id)
                if record is None or record.status is not RecordStatus.IN_PROGRESS:
                    return record
                placed = record.fold(pool.grade_order, pool.items, self._cfg)
                if not placed.done:
                    return record
                self._finish(record, placed, pool, self._now())
                uow.grade_placements.save(record)
                uow.commit()
                return record

        try:
            return retry_on_conflict(_txn)
        except ConcurrencyConflictError as exc:
            raise conflict("placement write conflict; please retry") from exc

    def _finish(self, record: PlacementRecord, placed: Placement, pool: _Pool, now: float) -> None:
        record.status = RecordStatus.COMPLETED
        record.completed_at = now
        record.results = [result_dict(s) for s in placed.subjects]
        record.path_seed = [
            s.to_dict() for s in seed_path(placed.subjects, pool.paths, self._grades)
        ]

    # ------------------------------------------------------------------------------- writes

    def start(
        self,
        student_ref: str,
        *,
        mode: PlacementMode,
        assisted: bool,
        pack_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Start a placement (``created=True``), or return the one in progress."""
        if mode is PlacementMode.EARLY_YEARS and not assisted:
            raise Problem(
                422,
                "ASSISTANCE_REQUIRED",
                "A grown-up helps with early-years placement",
                "early-years placement is never a written test: start it with assisted=true",
            )
        with self._uow() as uow:
            live = uow.grade_placements.latest(student_ref)
        if live is not None and live.status is RecordStatus.IN_PROGRESS:
            return self._view(student_ref, live, self._pool(live.pack_id)), False
        pack = pack_id or self._default_pack
        pool = self._pool(pack)
        subjects = subjects_in(pool.items, mode)
        if not subjects:
            raise Problem(
                409,
                "PLACEMENT_UNAVAILABLE",
                "Placement not available",
                "no published lesson has a question this placement can ask",
            )
        record = PlacementRecord(
            placement_id=f"{PLACEMENT_PREFIX}{uuid7()}",
            student_ref=student_ref,
            pack_id=pack,
            mode=mode,
            assisted=assisted,
            declared_grade_key=self._declared(student_ref, pool.grade_order),
            subjects=subjects,
            started_at=self._now(),
        )
        try:
            with self._uow() as uow:
                uow.grade_placements.add(record)
                uow.commit()
        except IntegrityError:
            # A concurrent start won the one-in-progress index: return that one.
            with self._uow() as uow:
                live = uow.grade_placements.latest(student_ref)
            if live is None or live.status is not RecordStatus.IN_PROGRESS:
                raise
            return self._view(student_ref, live, self._pool(live.pack_id)), False
        observability.record_event("taleem_grade_placement_started_total", mode=mode.value)
        return self._view(student_ref, record, pool), True

    def answer(
        self,
        student_ref: str,
        placement_id: str,
        *,
        item_ref: str,
        given: Answer,
        by: str,
        response_time_ms: int = 0,
    ) -> dict[str, Any]:
        """Score the current question on the server and fold it in. A repeat of an answered
        item changes nothing (``duplicate: true``)."""
        with self._uow() as uow:
            found = uow.grade_placements.get(placement_id)
        if found is None or found.student_ref != student_ref:
            raise not_found("placement not found")
        pool = self._pool(found.pack_id)

        def _txn() -> tuple[PlacementRecord, bool]:
            with self._uow() as uow:
                record = uow.grade_placements.get(placement_id)
                if record is None or record.student_ref != student_ref:
                    raise not_found("placement not found")
                if record.asked(item_ref):
                    return record, True
                if record.status is not RecordStatus.IN_PROGRESS:
                    raise Problem(
                        409, "PLACEMENT_COMPLETE", "Placement finished", "this placement is done"
                    )
                before = record.fold(pool.grade_order, pool.items, self._cfg)
                nxt = before.next_item
                if nxt is None or nxt.item_ref != item_ref:
                    raise Problem(
                        409,
                        "PLACEMENT_ITEM_MISMATCH",
                        "Not the current question",
                        "answer the question the placement is asking now",
                    )
                item = pool.views.get(item_ref)
                if item is None:  # unpublished between the read and this write
                    raise conflict("the placement question is no longer published")
                if not answer_fits(item, given):
                    raise Problem(
                        422,
                        "ANSWER_KIND_MISMATCH",
                        "Answer does not fit the item",
                        f"a {item.kind} item is answered with {ANSWER_FIELD[item.kind]!r}",
                    )
                outcome, _ = evaluate(item, given)
                now = self._now()
                if record.responses:  # strictly increasing: the fold never depends on ties
                    now = max(now, record.responses[-1].at + 1e-3)
                record.responses.append(
                    RecordedResponse(
                        item=nxt,
                        correct=outcome is Outcome.CORRECT,
                        at=now,
                        by=by,
                        response_time_ms=max(0, int(response_time_ms)),
                    )
                )
                after = record.fold(pool.grade_order, pool.items, self._cfg)
                if after.done:
                    self._finish(record, after, pool, now)
                uow.grade_placements.save(record)
                uow.commit()
                return record, False

        try:
            record, duplicate = retry_on_conflict(_txn)
        except ConcurrencyConflictError as exc:
            raise conflict(f"placement write conflict for {student_ref}") from exc
        observability.record_event("taleem_grade_placement_answers_total", by=by)
        return {**self._view(student_ref, record, pool), "duplicate": duplicate}

    # -------------------------------------------------------------------------------- views

    def _view(
        self, student_ref: str, record: PlacementRecord | None, pool: _Pool
    ) -> dict[str, Any]:
        modes = [m.value for m in PlacementMode if subjects_in(pool.items, m)]
        base: dict[str, Any] = {
            "student_ref": student_ref,
            "pack_id": pool.pack_id,
            "grade_order": list(pool.grade_order),
            "modes_available": modes,
            "subject_titles": dict(pool.subject_titles),
        }
        if record is None:
            return {
                **base,
                "status": "not_started" if modes else "unavailable",
                "placement_id": None,
                "mode": None,
                "assisted": False,
                "declared_grade_key": self._declared(student_ref, pool.grade_order),
                "subjects": [],
                "current_subject": None,
                "next_item": None,
                "path_seed": [],
                "started_at": None,
                "completed_at": None,
            }
        common = {
            **base,
            "placement_id": record.placement_id,
            "mode": record.mode.value,
            "assisted": record.assisted,
            "declared_grade_key": record.declared_grade_key,
            "started_at": record.started_at,
            "completed_at": record.completed_at,
        }
        if record.status is RecordStatus.COMPLETED:
            return {
                **common,
                "status": "completed",
                "subjects": list(record.results or []),
                "current_subject": None,
                "next_item": None,
                "path_seed": list(record.path_seed or []),
            }
        placed = record.fold(pool.grade_order, pool.items, self._cfg)
        current = placed.current
        nxt = placed.next_item
        view = pool.views.get(nxt.item_ref) if nxt is not None else None
        return {
            **common,
            "status": "in_progress",
            # Finished subjects show their placement; the subject being asked shows progress only.
            "subjects": [
                (
                    result_dict(s)
                    if s.done
                    else {
                        "subject_key": s.subject_key,
                        "done": False,
                        "items_used": s.items_used,
                        "max_items": s.max_items,
                    }
                )
                for s in placed.subjects
            ],
            "current_subject": current.subject_key if current else None,
            "next_item": (
                {
                    "item_ref": view.item_ref,
                    "subject_key": nxt.subject_key,
                    **view.learner_fields(),
                    "prompt": dict(view.prompt),
                    "options": list(view.options),
                    "read_aloud": Modality.ORAL in nxt.modalities,
                    "position": (current.items_used + 1) if current else 1,
                    "max_items": current.max_items if current else 0,
                }
                if view is not None and nxt is not None
                else None
            ),
            "path_seed": [],
        }
