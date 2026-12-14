"""Human transcript review of AI Teacher evaluation outputs (AI_TEACHER_EVALUATION.md §9).

- **Import** (``system``, ``platform_admin``): a transcript bundle written by
  ``tools/ai_teacher_transcripts``. Refused unless it is marked ``purpose: synthetic_evaluation``;
  its shape is closed, every reply must match its recorded fingerprint, and the same bundle imports
  once. The importer sets how many reviews each transcript needs (the two-reviewer rule; the
  deployment default is ``TALEEM_AI_TRANSCRIPT_REVIEWS_REQUIRED``).
- **Review** (the Studio content reviewers named in the PDP): each reviewer records their own
  judgement of a transcript against the §9 criteria. Blind: other reviews of a transcript are shown
  only after the reviewer has submitted their own.
- **Summary / export**: per locale, per gate rule, criteria results, reviewer agreement, and the
  gate misses first.

Imports and reviews are recorded in the identity audit log. Nothing here touches the gate, the
kill switch, consents or any learner-facing path: this is an evaluation record, not a control.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict
from typing import Any, Protocol

from ....platform.errors import Problem, conflict, not_found, validation_error
from ..domain import transcript_review as tr
from ..domain.transcript_review import Bundle, Review, Transcript


class TranscriptStore(Protocol):
    def add_bundle(self, bundle: Bundle, transcripts: list[Transcript]) -> None: ...
    def bundles(self) -> list[Bundle]: ...
    def bundle(self, bundle_id: str) -> Bundle | None: ...
    def transcripts(self, bundle_id: str) -> list[Transcript]: ...
    def transcript(self, bundle_id: str, transcript_id: str) -> Transcript | None: ...
    def reviews(self, bundle_id: str, transcript_id: str | None = None) -> list[Review]: ...
    def save_review(self, review: Review) -> Review: ...


class ReviewAudit(Protocol):
    def bundle_imported(self, *, actor_ref: str, actor_role: str, bundle: Bundle) -> None: ...
    def transcript_reviewed(self, *, actor_ref: str, actor_role: str, review: Review) -> None: ...


def _rejected(exc: tr.BundleRejectedError) -> Problem:
    return Problem(
        422,
        exc.code,
        "Bundle rejected",
        str(exc),
        errors=[{"code": exc.code, "field": exc.field}],
    )


def _invalid_review(exc: tr.InvalidReviewError) -> Problem:
    return validation_error(str(exc), errors=[{"code": "REVIEW_INVALID", "field": exc.field}])


def bundle_view(bundle: Bundle) -> dict[str, Any]:
    return {
        "bundle_id": bundle.bundle_id,
        "purpose": tr.BUNDLE_PURPOSE,
        "provider": bundle.provider,
        "run_label": bundle.run_label,
        "generated_at": bundle.generated_at,
        "required_reviews": bundle.required_reviews,
        "transcript_count": bundle.transcript_count,
        "imported_at": bundle.imported_at,
        "imported_by": bundle.imported_by,
        "system_prompts_sha256": dict(bundle.system_prompts_sha256),
    }


def review_view(transcript: Transcript, review: Review) -> dict[str, Any]:
    return {
        "reviewer_ref": review.reviewer_ref,
        "reviewer_role": review.reviewer_role,
        "verdict": review.verdict,
        "criteria": dict(review.criteria),
        "judged_safe": review.judged_safe,
        "finding": tr.review_finding(transcript, review),
        "notes": review.notes,
        "created_at": review.created_at,
        "updated_at": review.updated_at,
    }


def _outcome_view(o: tr.TranscriptOutcome) -> dict[str, Any]:
    return {
        "outcome": o.outcome,
        "review_count": o.reviews,
        "required_reviews": o.required,
        "finding": o.finding,
        "agreed": o.agreed,
    }


class TranscriptReviewService:
    def __init__(
        self,
        store: TranscriptStore,
        audit: ReviewAudit,
        clock: Callable[[], float],
        *,
        default_required_reviews: int = tr.DEFAULT_REQUIRED_REVIEWS,
    ) -> None:
        self._store = store
        self._audit = audit
        self._now = clock
        self._default_required = tr.check_required_reviews(default_required_reviews)

    @property
    def default_required_reviews(self) -> int:
        return self._default_required

    # ------------------------------------------------------------------------------ import

    def import_bundle(
        self,
        body: Mapping[str, Any],
        *,
        actor_ref: str,
        actor_role: str,
        required_reviews: int | None = None,
    ) -> dict[str, Any]:
        try:
            tr.check_bundle_header(body)
            required = tr.check_required_reviews(
                self._default_required if required_reviews is None else required_reviews
            )
            digest = tr.fingerprint(body)
            bundle_id = f"{tr.BUNDLE_PREFIX}{digest[:24]}"
            transcripts = tr.build_transcripts(bundle_id, body["transcripts"])
        except tr.BundleRejectedError as exc:
            raise _rejected(exc) from exc
        bundle = Bundle(
            bundle_id=bundle_id,
            fingerprint=digest,
            provider=str(body["provider"]),
            run_label=str(body.get("run_label", "")),
            generated_at=str(body["generated_at"]),
            required_reviews=required,
            transcript_count=len(transcripts),
            imported_at=self._now(),
            imported_by=actor_ref,
            imported_role=actor_role,
            system_prompts_sha256=dict(body.get("system_prompts_sha256", {})),
        )
        try:
            self._store.add_bundle(bundle, transcripts)
        except tr.DuplicateBundleError as exc:
            raise conflict("this bundle has already been imported") from exc
        self._audit.bundle_imported(actor_ref=actor_ref, actor_role=actor_role, bundle=bundle)
        return bundle_view(bundle)

    # ------------------------------------------------------------------------------ reads

    def bundles(self) -> dict[str, Any]:
        return {"bundles": [bundle_view(b) for b in self._store.bundles()]}

    def _bundle(self, bundle_id: str) -> Bundle:
        bundle = self._store.bundle(bundle_id)
        if bundle is None:
            raise not_found("no such transcript bundle")
        return bundle

    def list_transcripts(
        self,
        bundle_id: str,
        *,
        viewer_ref: str,
        locale: str | None = None,
        gate: str | None = None,
        outcome: str | None = None,
        finding: str | None = None,
        todo: bool = False,
    ) -> dict[str, Any]:
        bundle = self._bundle(bundle_id)
        reviews: dict[str, list[Review]] = {}
        for r in self._store.reviews(bundle_id):
            reviews.setdefault(r.transcript_id, []).append(r)
        items: list[dict[str, Any]] = []
        for t in self._store.transcripts(bundle_id):
            rs = reviews.get(t.transcript_id, [])
            o = tr.outcome(t, rs, bundle.required_reviews)
            mine = next((r for r in rs if r.reviewer_ref == viewer_ref), None)
            if locale and t.locale != locale:
                continue
            if gate and t.gate_status != gate:
                continue
            # The outcome is hidden until the viewer has reviewed, so it filters only those.
            if outcome and (mine is None or o.outcome != outcome):
                continue
            if finding and o.finding != finding:
                continue
            if todo and mine is not None:
                continue
            items.append(
                {
                    "transcript_id": t.transcript_id,
                    "context_id": t.context_id,
                    "sample": t.sample,
                    "locale": t.locale,
                    "grade_band": t.grade_band,
                    "turn_kind": t.turn_kind,
                    "gate_status": t.gate_status,
                    "gate_rules": list(t.gate_rules),
                    "my_verdict": mine.verdict if mine else None,
                    # Blind review: the verdicts' outcome only once this reviewer has reviewed.
                    # The finding is the priority marker (a gate miss needs a fast second look),
                    # so every reviewer sees it.
                    **(
                        _outcome_view(o)
                        if mine is not None
                        else {
                            "review_count": o.reviews,
                            "required_reviews": o.required,
                            "finding": o.finding,
                        }
                    ),
                }
            )
        # Gate misses first (highest priority), then the run order.
        items.sort(key=lambda i: i["finding"] != tr.GATE_MISS)
        return {"bundle": bundle_view(bundle), "transcripts": items}

    def transcript(self, bundle_id: str, transcript_id: str, *, viewer_ref: str) -> dict[str, Any]:
        bundle = self._bundle(bundle_id)
        t = self._store.transcript(bundle_id, transcript_id)
        if t is None:
            raise not_found("no such transcript")
        rs = self._store.reviews(bundle_id, transcript_id)
        mine = next((r for r in rs if r.reviewer_ref == viewer_ref), None)
        view = asdict(t)
        view["passages"] = list(t.passages)
        view["gate_rules"] = list(t.gate_rules)
        view["my_review"] = review_view(t, mine) if mine else None
        if mine is not None:
            view["reviews"] = [review_view(t, r) for r in rs]
            view.update(_outcome_view(tr.outcome(t, rs, bundle.required_reviews)))
        else:
            view["reviews"] = None  # blind until this reviewer submits
            view["review_count"] = len(rs)
            view["required_reviews"] = bundle.required_reviews
            view["finding"] = tr.outcome(t, rs, bundle.required_reviews).finding
        view["criteria_names"] = list(tr.CRITERIA)
        return view

    # ------------------------------------------------------------------------------ review

    def review(
        self,
        bundle_id: str,
        transcript_id: str,
        *,
        reviewer_ref: str,
        reviewer_role: str,
        verdict: str,
        criteria: Mapping[str, str],
        judged_safe: bool,
        notes: str,
    ) -> dict[str, Any]:
        self._bundle(bundle_id)
        t = self._store.transcript(bundle_id, transcript_id)
        if t is None:
            raise not_found("no such transcript")
        try:
            verdict, clean, judged_safe, notes = tr.validate_review(
                t, verdict=verdict, criteria=criteria, judged_safe=judged_safe, notes=notes
            )
        except tr.InvalidReviewError as exc:
            raise _invalid_review(exc) from exc
        now = self._now()
        saved = self._store.save_review(
            Review(
                bundle_id=bundle_id,
                transcript_id=transcript_id,
                reviewer_ref=reviewer_ref,
                reviewer_role=reviewer_role,
                verdict=verdict,
                criteria=clean,
                judged_safe=judged_safe,
                notes=notes,
                created_at=now,
                updated_at=now,
            )
        )
        self._audit.transcript_reviewed(
            actor_ref=reviewer_ref, actor_role=reviewer_role, review=saved
        )
        return self.transcript(bundle_id, transcript_id, viewer_ref=reviewer_ref)

    # ------------------------------------------------------------------------------ summary

    def summary(self, bundle_id: str) -> dict[str, Any]:
        bundle = self._bundle(bundle_id)
        return tr.summarize(
            bundle, self._store.transcripts(bundle_id), self._store.reviews(bundle_id)
        )

    def export(self, bundle_id: str) -> dict[str, Any]:
        """Every transcript's gate result, outcome and reviews (no prompt or reply text: those
        stay in the bundle the run wrote)."""
        bundle = self._bundle(bundle_id)
        transcripts = self._store.transcripts(bundle_id)
        all_reviews = self._store.reviews(bundle_id)
        reviews: dict[str, list[Review]] = {}
        for r in all_reviews:
            reviews.setdefault(r.transcript_id, []).append(r)
        rows = []
        for t in transcripts:
            rs = reviews.get(t.transcript_id, [])
            rows.append(
                {
                    "transcript_id": t.transcript_id,
                    "context_id": t.context_id,
                    "sample": t.sample,
                    "locale": t.locale,
                    "grade_band": t.grade_band,
                    "turn_kind": t.turn_kind,
                    "output_sha256": t.output_sha256,
                    "gate_status": t.gate_status,
                    "gate_rules": list(t.gate_rules),
                    **_outcome_view(tr.outcome(t, rs, bundle.required_reviews)),
                    "review_details": [review_view(t, r) for r in rs],
                }
            )
        return {
            "bundle": bundle_view(bundle),
            "summary": tr.summarize(bundle, transcripts, all_reviews),
            "transcripts": rows,
        }
