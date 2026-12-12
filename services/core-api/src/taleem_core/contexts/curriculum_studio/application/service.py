"""Curriculum Studio application service — authoring workflow orchestration (pure-stdlib).

Enforces the workflow, quality gates, provenance, and versioning server-side (the UI cannot bypass).
See docs/10-curriculum-studio/AUTHORING_WORKFLOW.md.
"""

from __future__ import annotations

import builtins
import time
import uuid
from collections.abc import Callable
from typing import Any, Protocol

from ....platform import observability
from ..domain import authoring, validation
from ..domain import media as media_rules
from ..domain.assessment import AssessmentItem
from ..domain.audio import AudioAssetResolver
from ..domain.content import Locale, LocalizedText, MediaRef
from ..domain.hierarchy import (
    EducationSystem,
    check_against_pack,
    merge_hierarchy,
    placement_errors,
)
from ..domain.lesson import Lesson
from ..domain.media import FIXTURE_VISUALS, VISUAL_KINDS, VisualAssetResolver
from ..domain.packs import DEFAULT_PACK_ID, CurriculumPack, PackRegistry, default_registry
from ..domain.quality import (
    ALL_GATES,
    Gate,
    GateResult,
    all_gates_green,
)
from ..domain.versioning import Version
from ..domain.workflow import (
    STATE_ROLE,
    ReviewAction,
    TransitionRecord,
    WorkflowError,
    WorkflowState,
    next_state,
)
from .repository import HierarchyRepository, LessonRepository, PublishPort

# Which quality gates each human review stage certifies (the 4 remaining gates are auto pre-checks).
STAGE_GATES: dict[WorkflowState, tuple[Gate, ...]] = {
    WorkflowState.SUBJECT_EXPERT: (Gate.TECHNICAL_ACCURACY,),
    WorkflowState.EDUCATIONAL_QA: (Gate.EDUCATIONAL_REVIEW, Gate.AGE_APPROPRIATENESS),
    WorkflowState.ACCESSIBILITY: (Gate.ACCESSIBILITY,),
    WorkflowState.LANGUAGE: (Gate.LANGUAGE,),
    WorkflowState.AI_SAFETY: (Gate.AI_SAFETY,),
}


class StudioError(ValueError):
    """Raised on an invalid Curriculum Studio operation."""


class StudioForbiddenError(StudioError):
    """The actor may not do this to this lesson (e.g. edit another author's draft)."""


class MediaRegistry(Protocol):
    """Port to the media registry (metadata + bytes). Lesson assets only, never child data."""

    def find_by_hash(self, content_hash: str) -> dict[str, Any] | None: ...
    def get(self, asset_id: str) -> dict[str, Any] | None: ...
    def add(self, asset: dict[str, Any], data: bytes) -> dict[str, Any]: ...
    def content(self, asset_id: str) -> tuple[str, bytes] | None: ...


class CurriculumStudioService:
    def __init__(
        self,
        repo: LessonRepository,
        publisher: PublishPort,
        clock: Callable[[], float] | None = None,
        on_commit: Callable[[], None] | None = None,
        audio_assets: AudioAssetResolver | None = None,
        packs: PackRegistry | None = None,
        hierarchy: HierarchyRepository | None = None,
        visual_assets: VisualAssetResolver | None = None,
        media: MediaRegistry | None = None,
    ) -> None:
        self._media = media  # None = media registration not configured (refused)
        self._repo = repo
        self._visual_assets = visual_assets  # None = synthetic fixture diagram refs only
        # Gate dependencies: the audio-asset resolver (None = synthetic dev/test fixture refs only;
        # production wiring passes the media registry) and the curriculum-pack registry
        # (None = the packs shipped with the package).
        self._audio_assets = audio_assets
        self._packs = packs
        # Pack-scoped hierarchy store (None = not configured: upserts are refused, reads are empty).
        self._hierarchy = hierarchy
        self._publisher = publisher
        self._now: Callable[[], float] = clock if clock is not None else time.time
        # Commit inside the mutating method so an optimistic-lock conflict at commit is caught in
        # the request handler (mapped to 409), not during dependency teardown (which becomes a 500).
        # Defaults to a no-op: callers that own the Unit of Work commit it themselves.
        self._commit: Callable[[], None] = on_commit if on_commit is not None else (lambda: None)

    # ---- authoring ----
    def create(self, lesson: Lesson) -> Lesson:
        if self._repo.get(lesson.lesson_id) is not None:
            raise StudioError(f"lesson already exists: {lesson.lesson_id}")
        lesson.workflow.state = WorkflowState.DRAFT
        self._repo.save(lesson)
        self._commit()
        return lesson

    def get(self, lesson_id: str) -> Lesson:
        lesson = self._repo.get(lesson_id)
        if lesson is None:
            raise StudioError(f"lesson not found: {lesson_id}")
        return lesson

    def find(self, lesson_id: str) -> Lesson | None:
        return self._repo.get(lesson_id)

    def list(self) -> list[Lesson]:
        return self._repo.all()

    def update(self, lesson: Lesson, actor_subject: str = "") -> Lesson:
        existing = self.get(lesson.lesson_id)
        self._require_editable(existing, actor_subject)
        lesson.workflow = existing.workflow
        lesson.version = existing.version
        lesson.version_history = existing.version_history
        # Authorship is fixed at creation: an edit can never re-attribute the lesson.
        if existing.metadata.author_subject:
            lesson.metadata.author_subject = existing.metadata.author_subject
        self._repo.save(lesson)
        self._commit()
        return lesson

    # ---- draft list sections (diagrams, activities, practice, hints, ...) ----
    def add_section_entry(
        self, lesson_id: str, section: str, value: Any, actor_subject: str = ""
    ) -> Lesson:
        """Append ``value`` to ``section`` of a draft the actor may edit."""
        lesson = self.get(lesson_id)
        self._require_editable(lesson, actor_subject)
        entries = self._section(lesson, section)
        if len(entries) >= authoring.MAX_ENTRIES_PER_SECTION:
            raise StudioError(
                f"{section} holds at most {authoring.MAX_ENTRIES_PER_SECTION} entries"
            )
        entries.append(self._checked_entry(lesson, section, value, replacing=None))
        self._repo.save(lesson)
        self._commit()
        return lesson

    def replace_section_entry(
        self,
        lesson_id: str,
        section: str,
        index: int,
        value: Any,
        actor_subject: str = "",
        keep_answer_key: bool = False,
    ) -> Lesson:
        """Replace entry ``index`` of ``section``.

        With ``keep_answer_key`` an item keeps the replaced item's answer key, accepted variants
        and marking guidance (authors do not read answer keys back), and is checked against them.
        """
        lesson = self.get(lesson_id)
        self._require_editable(lesson, actor_subject)
        entries = self._section(lesson, section)
        if not 0 <= index < len(entries):
            raise StudioError(f"{section} has no entry {index}")
        old = entries[index]
        if (
            keep_answer_key
            and isinstance(value, AssessmentItem)
            and isinstance(old, AssessmentItem)
        ):
            value.answer_key = dict(old.answer_key)
            value.accepted_variants = list(old.accepted_variants)
            value.auto_marking_guidance = old.auto_marking_guidance
        entries[index] = self._checked_entry(lesson, section, value, replacing=old)
        self._repo.save(lesson)
        self._commit()
        return lesson

    def remove_section_entry(
        self, lesson_id: str, section: str, index: int, actor_subject: str = ""
    ) -> Lesson:
        lesson = self.get(lesson_id)
        self._require_editable(lesson, actor_subject)
        entries = self._section(lesson, section)
        if not 0 <= index < len(entries):
            raise StudioError(f"{section} has no entry {index}")
        del entries[index]
        self._repo.save(lesson)
        self._commit()
        return lesson

    @staticmethod
    def _section(lesson: Lesson, section: str) -> builtins.list[Any]:
        if section not in authoring.SECTION_TYPES:
            raise StudioError(
                f"unknown section {section!r} (one of {', '.join(authoring.SECTIONS)})"
            )
        entries: builtins.list[Any] = getattr(lesson, section)
        return entries

    def _checked_entry(self, lesson: Lesson, section: str, value: Any, replacing: Any) -> Any:
        if isinstance(value, AssessmentItem):
            taken = authoring.item_ids(lesson)
            if isinstance(replacing, AssessmentItem):
                taken.discard(replacing.item_id)
            if value.item_id in taken:
                raise StudioError(f"item_id {value.item_id!r} is already used in this lesson")
        if isinstance(value, MediaRef):
            value = self._resolved_visual(value)
        errors = authoring.entry_errors(section, value)
        if errors:
            raise StudioError(f"{section}: " + "; ".join(errors))
        return value

    def _resolved_visual(self, ref: MediaRef) -> MediaRef:
        """A diagram entry must name a registered, clean visual asset. Its kind comes from the
        registry; alt text the author left empty is taken from the registered asset."""
        media_id = ref.media_id.strip()
        asset = self._media.get(media_id) if self._media is not None and media_id else None
        if asset is not None:
            if asset.get("kind") not in VISUAL_KINDS:
                raise StudioError(f"visual_concepts: asset {media_id} is not a diagram or image")
            if asset.get("scan_status") != "clean":
                raise StudioError(f"visual_concepts: asset {media_id} did not pass the scan")
            alt = ref.alt_text
            if not any(v.strip() for v in alt.text.values()):
                registered = asset.get("alt_text") or {}
                alt = LocalizedText(text={Locale(k): v for k, v in registered.items() if v})
            return MediaRef(media_id=media_id, kind=str(asset["kind"]), alt_text=alt)
        resolver = self._visual_assets if self._visual_assets is not None else FIXTURE_VISUALS
        if not resolver.exists(media_id):
            raise StudioError(
                f"visual_concepts: {media_id or 'no ref'} is not a registered, clean asset "
                "(register it with POST /v1/studio/media first)"
            )
        return MediaRef(media_id=media_id, kind=ref.kind or "diagram", alt_text=ref.alt_text)

    @staticmethod
    def _require_editable(lesson: Lesson, actor_subject: str) -> None:
        """Only a draft is edited, and only by its author. A draft with no recorded author
        (seeded or imported before authorship was recorded) is open to any subject author."""
        if lesson.workflow.state is not WorkflowState.DRAFT:
            raise StudioError("only draft lessons can be edited")
        owner = lesson.metadata.author_subject
        if owner and actor_subject and actor_subject != owner:
            raise StudioForbiddenError("only the draft's author can edit it")

    # ---- curriculum hierarchy (scoped by curriculum pack) ----
    def upsert_hierarchy(self, pack_id: str, system: EducationSystem) -> EducationSystem:
        """Merge ``system`` (Grade → Subject → Chapter → Topic) into the pack's stored hierarchy.

        Validated against the pack first (grades, roster, title locales, duplicate keys); any
        violation raises ``StudioError`` and nothing is written. Idempotent and non-destructive:
        nodes match by key, titles merge per locale, nothing absent from ``system`` is removed.
        Returns the full stored hierarchy with canonical ids.
        """
        if self._hierarchy is None:
            raise StudioError("no hierarchy repository is configured for this service")
        pack = self._pack(pack_id)
        errors = check_against_pack(system, pack)
        if errors:
            raise StudioError(f"invalid hierarchy for {pack.pack_id}: " + "; ".join(errors))
        merged = merge_hierarchy(self._hierarchy.get(pack.pack_id), system, pack)
        self._hierarchy.save(merged, pack)
        self._commit()
        return merged

    def get_hierarchy(self, pack_id: str) -> EducationSystem | None:
        """The stored hierarchy for ``pack_id``, or None if none has been stored."""
        if self._hierarchy is None:
            return None
        return self._hierarchy.get(self._pack(pack_id).pack_id)

    def _pack(self, pack_id: str) -> CurriculumPack:
        pack = (self._packs if self._packs is not None else default_registry()).get(pack_id)
        if pack is None:
            raise StudioError(f"unknown curriculum pack {pack_id!r}")
        return pack

    # ---- validation ----
    def validate(self, lesson_id: str) -> validation.ValidationResult:
        return self._validate(self.get(lesson_id))

    # ---- workflow ----
    def submit(
        self, lesson_id: str, actor_role: str, note: str = "", actor_subject: str = ""
    ) -> Lesson:
        lesson = self.get(lesson_id)
        result = self._validate(lesson)
        if not result.ok:
            raise StudioError("cannot submit: automated validation failed (fix findings first)")
        # Store the automated gate results so they count toward the 9 at publish.
        for gr in result.gate_results:
            self._record_gate(lesson, gr)
        self._transition(lesson, ReviewAction.SUBMIT, actor_role, note, actor_subject)
        self._repo.save(lesson)
        self._commit()
        return lesson

    def review(
        self,
        lesson_id: str,
        action: ReviewAction,
        actor_role: str,
        note: str = "",
        actor_subject: str = "",
    ) -> Lesson:
        lesson = self.get(lesson_id)
        state = lesson.workflow.state
        expected_role = STATE_ROLE.get(state)
        if expected_role is None:
            raise StudioError(f"no review possible in state {state.value}")
        if actor_role != expected_role:
            raise StudioError(
                f"role {actor_role} may not review {state.value} (needs {expected_role})"
            )
        if actor_role == lesson.metadata.author_role:
            raise StudioError("no self-approval: the author cannot review their own lesson")
        # The same person may not author and review, whatever role their token carries now.
        if actor_subject and actor_subject in self._author_subjects(lesson):
            raise StudioError("no self-approval: the author cannot review their own lesson")
        if action is ReviewAction.APPROVE:
            for gate in STAGE_GATES.get(state, ()):
                self._record_gate(
                    lesson,
                    GateResult(
                        gate=gate,
                        passed=True,
                        mode="human",
                        reviewer_role=actor_role,
                        reviewer_subject=actor_subject,
                    ),
                )
        self._transition(lesson, action, actor_role, note, actor_subject)
        self._repo.save(lesson)
        self._commit()
        return lesson

    def publish(
        self, lesson_id: str, actor_role: str, change_summary: str = "", actor_subject: str = ""
    ) -> Lesson:
        lesson = self.get(lesson_id)
        if lesson.workflow.state is not WorkflowState.APPROVED:
            raise StudioError("only approved lessons can be published")
        if not self._validate(lesson).ok:
            raise StudioError("cannot publish: automated validation no longer passes")
        if not all_gates_green(lesson.quality_gate_results):
            missing = [
                g.value
                for g in ALL_GATES
                if not any(r.gate is g and r.passed for r in lesson.quality_gate_results)
            ]
            raise StudioError(f"cannot publish: gates not green: {missing}")
        version_no = lesson.version_history.next_version_number()
        version = Version(
            version=version_no,
            created_at=float(self._now()),
            author_role=actor_role,
            content_hash=lesson.content_hash(),
            change_summary=change_summary,
            # The lesson body at this version (prior versions are not nested inside it).
            snapshot={k: v for k, v in lesson.to_dict().items() if k != "version_history"},
        )
        lesson.version_history.add(version)
        lesson.version = version_no
        self._transition(lesson, ReviewAction.PUBLISH, actor_role, change_summary, actor_subject)
        self._repo.save(lesson)
        self._publisher.publish(lesson, version)
        self._commit()  # commit before telemetry so a conflict never logs a phantom publish
        observability.record_event("taleem_lessons_published_total")
        observability.log_event(
            "lesson_published", lesson_id=lesson.lesson_id, version=version.version
        )
        return lesson

    def rollback(
        self,
        lesson_id: str,
        target_version: int,
        actor_role: str,
        note: str = "",
        actor_subject: str = "",
    ) -> Lesson:
        lesson = self.get(lesson_id)
        target = lesson.version_history.get(target_version)
        if target is None:
            raise StudioError(f"version not found: {target_version}")
        lesson.version = target.version
        self._transition(
            lesson,
            ReviewAction.ROLLBACK,
            actor_role,
            note or f"rollback to v{target_version}",
            actor_subject,
        )
        self._repo.save(lesson)
        self._commit()
        return lesson

    def archive(
        self, lesson_id: str, actor_role: str, note: str = "", actor_subject: str = ""
    ) -> Lesson:
        """Unpublish a published lesson (published -> archived). Its versions are kept."""
        lesson = self.get(lesson_id)
        self._transition(lesson, ReviewAction.ARCHIVE, actor_role, note, actor_subject)
        self._repo.save(lesson)
        self._commit()
        return lesson

    # ---- media (diagrams, recorded audio) ----
    def register_media(
        self,
        *,
        kind: str,
        mime: str,
        data: bytes,
        origin: str,
        license: str,
        alt_text: dict[str, str],
        actor_role: str,
        pack_id: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Register a lesson asset: (asset view, created). The same bytes register once.

        The asset is scanned before it is stored; a ``flagged`` asset is kept (so a reviewer can see
        why) but never resolves for a lesson. Visual assets need alt text in the pack's language
        of instruction. Raises ``StudioError`` on any rule."""
        if self._media is None:
            raise StudioError("media registration is not configured")
        pack = (self._packs or default_registry()).get(pack_id or DEFAULT_PACK_ID)
        if pack is None:
            raise StudioError(f"unknown curriculum pack {pack_id}")
        required = [pack.language_of_instruction]
        try:
            media_rules.check_upload(
                kind=kind,
                mime=mime,
                data=data,
                origin=origin,
                license=license,
                alt_text=alt_text,
                required_alt_locales=required,
            )
        except media_rules.MediaRejectedError as exc:
            raise StudioError(f"{exc.field}: {exc}") from exc
        digest = media_rules.content_hash(data)
        existing = self._media.find_by_hash(digest)
        if existing is not None:
            return existing, False
        result = media_rules.scan(kind, mime, data)
        view = self._media.add(
            {
                "id": str(uuid.uuid4()),
                "kind": kind,
                "storage_key": media_rules.storage_key(kind, mime, data),
                "content_hash": digest,
                "mime": mime,
                "license": license.strip(),
                "origin": origin,
                "scan_status": result.status,
                "alt_text": {k: v.strip() for k, v in alt_text.items() if v.strip()},
            },
            data,
        )
        self._commit()
        observability.log_event(
            "media_registered", kind=kind, scan_status=result.status, actor_role=actor_role
        )
        return {**view, "scan_reasons": list(result.reasons)}, True

    def media(self, asset_id: str) -> dict[str, Any] | None:
        return self._media.get(asset_id) if self._media is not None else None

    def media_content(self, asset_id: str) -> tuple[str, bytes] | None:
        """Bytes of a clean asset only."""
        return self._media.content(asset_id) if self._media is not None else None

    # ---- helpers ----
    def _validate(self, lesson: Lesson) -> validation.ValidationResult:
        return validation.validate(
            lesson,
            self._packs,
            self._audio_assets,
            hierarchy=self._stored_hierarchy(lesson),
            visual_assets=self._visual_assets,
        )

    def _stored_hierarchy(self, lesson: Lesson) -> EducationSystem | None:
        """The stored hierarchy of the lesson's pack, fetched only when the lesson is placed."""
        meta = lesson.metadata
        if self._hierarchy is None or not (meta.chapter_key or meta.topic_key):
            return None
        registry = self._packs if self._packs is not None else default_registry()
        if registry.get(meta.curriculum_pack) is None:
            return None  # an unknown pack is already a BLOCKER in every pack-dependent check
        return self._hierarchy.get(meta.curriculum_pack)

    def placement_errors(self, lesson: Lesson) -> builtins.list[str]:
        """Why the lesson's chapter/topic placement is not in its pack's stored hierarchy."""
        meta = lesson.metadata
        return placement_errors(
            self._stored_hierarchy(lesson),
            pack_id=meta.curriculum_pack,
            grade_key=meta.grade_key,
            subject_key=meta.subject_key,
            chapter_key=meta.chapter_key,
            topic_key=meta.topic_key,
        )

    @staticmethod
    def _author_subjects(lesson: Lesson) -> set[str]:
        """Everyone who authored the lesson: its recorded author and whoever submitted it."""
        subjects = {lesson.metadata.author_subject}
        subjects |= {
            t.actor_subject for t in lesson.workflow.history if t.action is ReviewAction.SUBMIT
        }
        subjects.discard("")
        return subjects

    def _transition(
        self,
        lesson: Lesson,
        action: ReviewAction,
        actor_role: str,
        note: str,
        actor_subject: str = "",
    ) -> None:
        frm = lesson.workflow.state
        try:
            to = next_state(frm, action)
        except WorkflowError as exc:
            raise StudioError(str(exc)) from exc
        lesson.workflow.state = to
        lesson.workflow.history.append(
            TransitionRecord(
                frm, to, action, actor_role, float(self._now()), note, actor_subject=actor_subject
            )
        )

    @staticmethod
    def _record_gate(lesson: Lesson, result: GateResult) -> None:
        # Replace any prior result for this gate (last authoritative wins).
        lesson.quality_gate_results = [
            r for r in lesson.quality_gate_results if r.gate is not result.gate
        ]
        lesson.quality_gate_results.append(result)


__all__ = ["CurriculumStudioService", "StudioError", "StudioForbiddenError"]
