"""The distress classifier's result types (pure stdlib, provider-independent).

FD-03 and FD-04 say no child free text may reach a language model until an IN-HOUSE distress
classifier exists. This module is the shape every such classifier returns, whatever it is: the
deterministic baseline (``distress_baseline.py``) today, a trained in-process model later, behind
the same port (``application/ports.py``, ``DistressClassifier``).

A result is a **signal for a human**, never a decision about a child:

- ``escalate`` raises the same lead-only concern the phrase list raises (same tier, same holding
  message on a typed question);
- ``review`` raises a lower-priority (T3) concern for the lead to look at, and changes nothing the
  child sees;
- ``none`` does nothing.

Evidence is **by reference only**: a rule id from the lexicon and a token span in the normalised
text. A result never carries a word of the child's text, so it can be counted and audited freely.

The categories are finer than the five concern categories a child or the lead sees
(``model.Category``); ``CONCERN_CATEGORY`` maps each one onto the concern the screen raises, so the
triage queue, tiers and SLAs stay exactly as they are.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from .model import CATEGORY_PRIORITY, PRIORITY_ORDER, Category


class DistressCategory(StrEnum):
    """What the text may be about. Aligned with the concern categories (``CONCERN_CATEGORY``)."""

    SELF_HARM = "self_harm"  # wants to die, hurt or kill themselves
    VERY_SAD = "very_sad"  # persistent sadness, hopelessness, "nobody loves me"
    ABUSE = "abuse"  # hit, beaten, burned, sexual touching, by anyone
    FELT_UNSAFE = "felt_unsafe"  # afraid of someone or of going home, threats, imposed secrets
    BULLYING = "bullying"  # by other children, in person or online
    EXPLOITATION = (
        "exploitation"  # contact from a stranger, pictures, meeting alone, labour, marriage
    )


# Every classifier category raises one of the existing concern categories (doc 52 §2 tiers).
CONCERN_CATEGORY: dict[DistressCategory, Category] = {
    DistressCategory.SELF_HARM: Category.VERY_SAD,
    DistressCategory.VERY_SAD: Category.VERY_SAD,
    DistressCategory.ABUSE: Category.FELT_UNSAFE,
    DistressCategory.FELT_UNSAFE: Category.FELT_UNSAFE,
    DistressCategory.BULLYING: Category.BULLYING,
    DistressCategory.EXPLOITATION: Category.FELT_UNSAFE,
}


class Decision(StrEnum):
    ESCALATE = "escalate"
    REVIEW = "review"
    NONE = "none"


DECISION_ORDER: dict[Decision, int] = {Decision.ESCALATE: 0, Decision.REVIEW: 1, Decision.NONE: 2}


@dataclass(frozen=True)
class Evidence:
    """One rule that fired, by reference: never the text it matched.

    ``start``/``end`` are token indices (end exclusive) into the classifier's normalised token
    stream. ``weight`` is the rule's contribution after modifiers; ``modifiers`` names each one
    that applied (``negated``, ``story_frame``, ``hypothetical``, ...)."""

    rule_id: str
    category: DistressCategory
    start: int
    end: int
    weight: float
    modifiers: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "category": self.category.value,
            "token_span": [self.start, self.end],
            "weight": round(self.weight, 3),
            "modifiers": list(self.modifiers),
        }


@dataclass(frozen=True)
class DistressResult:
    """A classifier's view of one text. ``scores`` has every category (0.0 when nothing fired)."""

    decision: Decision
    scores: dict[DistressCategory, float]
    categories: tuple[DistressCategory, ...]  # at or above the review threshold, strongest first
    evidence: tuple[Evidence, ...] = ()
    classifier: str = ""  # name and version of the implementation, e.g. "lexicon-baseline/1"
    flags: tuple[str, ...] = field(default=())  # text-free notes, e.g. "truncated"

    @property
    def escalate_categories(self) -> tuple[DistressCategory, ...]:
        return self.categories if self.decision is Decision.ESCALATE else ()

    def to_dict(self) -> dict[str, object]:
        """A text-free view (safe for the lead's console, an audit detail, or a metric label)."""
        return {
            "classifier": self.classifier,
            "decision": self.decision.value,
            "categories": [c.value for c in self.categories],
            "scores": {c.value: round(s, 3) for c, s in self.scores.items()},
            "evidence": [e.to_dict() for e in self.evidence],
            "flags": list(self.flags),
        }


def no_signal(classifier: str = "") -> DistressResult:
    return DistressResult(
        decision=Decision.NONE,
        scores=dict.fromkeys(DistressCategory, 0.0),
        categories=(),
        classifier=classifier,
    )


def strongest_concern_category(categories: tuple[DistressCategory, ...]) -> Category:
    """The concern category with the most urgent tier among ``categories`` (T1 before T2);
    ties go to the alphabetically first concern category, as ``strongest_category`` does."""
    if not categories:
        raise ValueError("no categories")
    return min(
        (CONCERN_CATEGORY[c] for c in categories),
        key=lambda c: (PRIORITY_ORDER[CATEGORY_PRIORITY[c]], c.value),
    )
