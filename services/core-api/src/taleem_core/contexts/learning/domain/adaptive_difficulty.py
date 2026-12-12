"""Mastery-adaptive next item: difficulty, remediation and spaced review (pure, deterministic).

The decision engine (``decision.select_next``) chooses WHAT to teach next (which objective, and
whether to teach, review, remediate or step back). Inside a lesson, the deterministic teacher must
also choose WHICH item comes next and how hard it should be. This module makes that choice from
the mastery evidence the learning context already records — the learner's ``ObjectiveMastery``
(BKT estimate, state, correct streak, consecutive failures, misconceptions, memory schedule) and
the ``AssessmentEvidence`` rows for the lesson's items — and from the learner's school stage
(``ai_teacher_stage``: question kinds suited to the stage, and how quickly to step up).

1. ``choose_next_step`` — the next step's kind and difficulty band, with reason codes:
   ``remediate`` (an active confirmed misconception, or repeated failure: step down to INTRO and
   target the misconception), ``review`` (a spaced review is due: retrieval at CORE), ``introduce``
   (no evidence yet), ``stretch`` (mastered, or a long-enough correct streak on a solid estimate),
   else ``practise`` at INTRO (shaky) or CORE.
2. ``select_next_item`` — the lesson item that fits the step: a misconception-targeted item for
   remediation; an item answered correctly longest ago for review (retrieval practice); else the
   nearest difficulty band, preferring items not yet answered correctly and never repeating the
   item just answered when another fits.

Item difficulty. Lesson items carry no authored difficulty yet, so it is derived from the authored
order, which the content standard writes easy to hard: interactive activities (the leading items)
and the first third of the practice questions are INTRO, the middle third CORE, the last third
STRETCH (``item_difficulty``). When items gain an authored difficulty, only that function changes.

No answer key is read or returned: the result names an item reference and a band only.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from .ai_teacher_stage import InstructionalProfile
from .curriculum_view import ItemView, LessonView
from .knowledge import AssessmentEvidence, ObjectiveMastery
from .values import InteractionContext, MasteryState, MisconceptionState, Outcome

# Evidence that is not practice on the lesson (placement and examination answers).
_NOT_PRACTICE = frozenset({InteractionContext.DIAGNOSTIC, InteractionContext.SUMMATIVE})
RECENT_ATTEMPTS = 4  # the window for "how is the learner doing right now"
SHAKY_MASTERY = 0.4  # below this estimate, practise at INTRO
SOLID_MASTERY = 0.6  # at or above this estimate (with a streak), step up to STRETCH
DEFAULT_PROMOTE_STREAK = 3  # without a stage profile
REMEDIATE_AFTER_FAILURES = 2


class Difficulty(StrEnum):
    # The same labels as ``ai_teacher.recommended_difficulty`` (the plan's practice bands).
    INTRO = "INTRO"
    CORE = "CORE"
    STRETCH = "STRETCH"


class StepKind(StrEnum):
    INTRODUCE = "introduce"
    PRACTISE = "practise"
    STRETCH = "stretch"
    REMEDIATE = "remediate"
    REVIEW = "review"


@dataclass(frozen=True)
class NextStep:
    kind: StepKind
    difficulty: Difficulty
    reasons: tuple[str, ...]
    misconception_ref: str = ""  # the misconception a remediation step targets, if any


@dataclass(frozen=True)
class NextItem:
    step: NextStep
    item_ref: str | None  # None: no playable item fits (the lesson has none)
    item_difficulty: Difficulty | None

    def to_dict(self) -> dict[str, object]:
        """The learner-facing JSON: references and bands only, never an answer key."""
        return {
            "kind": self.step.kind.value,
            "difficulty": self.step.difficulty.value,
            "item_ref": self.item_ref,
            "item_difficulty": self.item_difficulty.value if self.item_difficulty else None,
            "misconception_ref": self.step.misconception_ref or None,
            "reasons": list(self.step.reasons),
        }


# ============================================================================ the step


def _practice(
    evidence: Sequence[AssessmentEvidence], objective_code: str
) -> list[AssessmentEvidence]:
    rows = [
        e for e in evidence if e.objective_code == objective_code and e.context not in _NOT_PRACTICE
    ]
    return sorted(rows, key=lambda e: (e.occurred_at, e.evidence_id))


def _targeted_misconception(obj: ObjectiveMastery, *, struggling: bool) -> str:
    """The misconception to remediate: a confirmed/recurred one first (most recent), else — when
    the learner keeps failing — the most recent suspected one; else ""."""
    active = sorted(obj.active_misconceptions(), key=lambda m: m.last_detected_at, reverse=True)
    for m in active:
        if m.state in (MisconceptionState.CONFIRMED, MisconceptionState.RECURRED):
            return m.misconception_ref
    if struggling and active:
        return active[0].misconception_ref
    return ""


def choose_next_step(
    obj: ObjectiveMastery | None,
    evidence: Sequence[AssessmentEvidence],
    now: float,
    profile: InstructionalProfile | None = None,
) -> NextStep:
    """The next step on one objective, from the recorded mastery evidence (see module doc)."""
    if obj is None:
        return NextStep(StepKind.INTRODUCE, Difficulty.INTRO, ("no_evidence",))
    history = _practice(evidence, obj.objective_code)
    struggling = obj.consecutive_failures >= REMEDIATE_AFTER_FAILURES
    ref = _targeted_misconception(obj, struggling=struggling)
    if ref:
        return NextStep(
            StepKind.REMEDIATE,
            Difficulty.INTRO,
            (f"misconception_active:{ref}",)
            + ((f"consecutive_failures:{obj.consecutive_failures}",) if struggling else ()),
            ref,
        )
    if struggling:
        return NextStep(
            StepKind.REMEDIATE,
            Difficulty.INTRO,
            (f"consecutive_failures:{obj.consecutive_failures}",),
        )
    due = (
        obj.state in (MasteryState.MASTERED, MasteryState.NEEDS_REVIEW, MasteryState.AT_RISK)
        and obj.memory.next_review_at > 0
        and obj.memory.next_review_at <= now
    )
    if due:
        return NextStep(StepKind.REVIEW, Difficulty.CORE, ("review_due", f"state:{obj.state}"))
    if obj.attempts == 0 and not history:
        if obj.placed_secure:
            return NextStep(StepKind.PRACTISE, Difficulty.CORE, ("placement_secure",))
        return NextStep(StepKind.INTRODUCE, Difficulty.INTRO, ("no_evidence",))
    if obj.state is MasteryState.MASTERED:
        return NextStep(StepKind.STRETCH, Difficulty.STRETCH, ("mastered",))
    recent = history[-RECENT_ATTEMPTS:]
    accuracy = sum(e.outcome is Outcome.CORRECT for e in recent) / len(recent) if recent else None
    if obj.mastery.value < SHAKY_MASTERY or (accuracy is not None and accuracy < 0.5):
        reasons = [f"mastery:{obj.mastery.value:.2f}"]
        if accuracy is not None:
            reasons.append(f"recent_accuracy:{accuracy:.2f}")
        return NextStep(StepKind.PRACTISE, Difficulty.INTRO, tuple(reasons))
    promote = profile.promote_after_streak if profile is not None else DEFAULT_PROMOTE_STREAK
    if obj.correct_streak >= promote and obj.mastery.value >= SOLID_MASTERY:
        return NextStep(
            StepKind.STRETCH,
            Difficulty.STRETCH,
            (f"correct_streak:{obj.correct_streak}", f"mastery:{obj.mastery.value:.2f}"),
        )
    return NextStep(StepKind.PRACTISE, Difficulty.CORE, (f"mastery:{obj.mastery.value:.2f}",))


# ============================================================================ the item


def item_difficulty(lesson: LessonView, item: ItemView) -> Difficulty:
    """The item's band, from the authored easy-to-hard order (see module doc)."""
    refs = [q.item_ref for q in lesson.practice_questions]
    if item.item_ref not in refs:
        return Difficulty.INTRO  # an interactive activity (or an item outside the practice set)
    position = refs.index(item.item_ref)
    third = len(refs) / 3
    if position < third:
        return Difficulty.INTRO
    if position < 2 * third:
        return Difficulty.CORE
    return Difficulty.STRETCH


_NEAREST: dict[Difficulty, tuple[Difficulty, ...]] = {
    Difficulty.INTRO: (Difficulty.INTRO, Difficulty.CORE, Difficulty.STRETCH),
    Difficulty.CORE: (Difficulty.CORE, Difficulty.INTRO, Difficulty.STRETCH),
    Difficulty.STRETCH: (Difficulty.STRETCH, Difficulty.CORE, Difficulty.INTRO),
}


def _targets(item: ItemView, ref: str) -> bool:
    return item.misconception == ref or ref in item.option_misconceptions.values()


def select_next_item(
    lesson: LessonView,
    step: NextStep,
    evidence: Sequence[AssessmentEvidence],
    profile: InstructionalProfile | None = None,
) -> ItemView | None:
    """The lesson item that fits ``step`` (deterministic; authored order breaks ties)."""
    pool = [i for i in lesson.practice_items if i.playable]
    if profile is not None:
        suited = [i for i in pool if profile.allows_kind(i.kind)]
        pool = suited or pool  # never strand a learner on a lesson authored for another stage
    if not pool:
        return None
    refs = {i.item_ref for i in pool}
    history = [e for e in _practice(evidence, lesson.objective_code) if e.item_ref in refs]
    last_outcome: dict[str, tuple[Outcome, float]] = {}
    for e in history:
        last_outcome[e.item_ref] = (e.outcome, e.occurred_at)
    just_answered = history[-1].item_ref if history else ""
    order = {i.item_ref: n for n, i in enumerate(lesson.practice_items)}

    def solved(i: ItemView) -> bool:
        return last_outcome.get(i.item_ref, (None, 0.0))[0] is Outcome.CORRECT

    def fresh_first(items: list[ItemView]) -> list[ItemView]:
        """Not yet solved first, then the longest-ago solved; the item just answered last."""
        return sorted(
            items,
            key=lambda i: (
                i.item_ref == just_answered,
                solved(i),
                last_outcome.get(i.item_ref, (None, 0.0))[1],
                order[i.item_ref],
            ),
        )

    if step.kind is StepKind.REMEDIATE and step.misconception_ref:
        targeted = [i for i in pool if _targets(i, step.misconception_ref)]
        if targeted:
            return fresh_first(targeted)[0]
    if step.kind is StepKind.REVIEW:
        # Retrieval practice: what the learner once got right, longest ago first.
        retrieved = sorted(
            (i for i in pool if solved(i)),
            key=lambda i: (
                i.item_ref == just_answered,
                last_outcome[i.item_ref][1],
                order[i.item_ref],
            ),
        )
        if retrieved:
            return retrieved[0]
    for band in _NEAREST[step.difficulty]:
        candidates = [i for i in pool if item_difficulty(lesson, i) is band]
        if candidates:
            ranked = fresh_first(candidates)
            # Prefer a nearer band over re-serving an item already solved in this one.
            if not solved(ranked[0]) and ranked[0].item_ref != just_answered:
                return ranked[0]
    return fresh_first(pool)[0]


def next_item(
    lesson: LessonView,
    obj: ObjectiveMastery | None,
    evidence: Sequence[AssessmentEvidence],
    now: float,
    profile: InstructionalProfile | None = None,
) -> NextItem:
    """The deterministic teacher's next item on this lesson, with its step and reasons."""
    step = choose_next_step(obj, evidence, now, profile)
    item = select_next_item(lesson, step, evidence, profile)
    return NextItem(
        step=step,
        item_ref=item.item_ref if item is not None else None,
        item_difficulty=item_difficulty(lesson, item) if item is not None else None,
    )
