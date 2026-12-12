"""Draft authoring of a lesson's list sections (pure-stdlib).

A draft's list sections — diagrams, activities, practice questions, homework, hints, misconceptions,
remediation routes and worked examples — are edited one entry at a time (add, replace, remove).
This module names the editable sections, the value type each holds, and the rules an entry must
meet *when it is written*. They are the existing rules, applied early so an author hears about a
broken answer key on save rather than at submit: ``interaction.answer_key_errors`` for every item,
plus the one thing the interaction contract asks of a new choose item that old content may lack
(an explicit ``correct_option``). Nothing here relaxes a gate; ``validation.validate`` still runs
on the whole lesson at submit and publish.
"""

from __future__ import annotations

from typing import Any

from .assessment import AssessmentItem, ItemType
from .content import Hint, LocalizedText, MediaRef, Misconception, WorkedExample
from .interaction import CHOOSE, answer_key_errors, interaction_kind
from .lesson import Lesson, RemediationRoute

# Section name -> the value type its entries hold.
ITEM_SECTIONS: tuple[str, ...] = (
    "interactive_activities",
    "practice_questions",
    "homework",
    "challenge_problems",
)
SECTION_TYPES: dict[str, type[Any]] = {
    "visual_concepts": MediaRef,
    **dict.fromkeys(ITEM_SECTIONS, AssessmentItem),
    "hints": Hint,
    "common_misconceptions": Misconception,
    "adaptive_remediation": RemediationRoute,
    "worked_examples": WorkedExample,
}
SECTIONS: tuple[str, ...] = tuple(SECTION_TYPES)

# Bounds that keep one draft reviewable and its offline package small.
MAX_ENTRIES_PER_SECTION = 50
MAX_OPTIONS = 12


def _has_text(text: LocalizedText) -> bool:
    return any(v.strip() for v in text.text.values())


def item_errors(item: AssessmentItem) -> list[str]:
    """Why ``item`` may not be written to a draft (empty = it may)."""
    errors: list[str] = []
    if not item.item_id.strip():
        errors.append("item_id is required")
    if not item.objective_ref.strip():
        errors.append("objective_ref (the SLO the item assesses) is required")
    if not _has_text(item.stem):
        errors.append("the stem needs text in at least one locale")
    if len(item.options) > MAX_OPTIONS:
        errors.append(f"at most {MAX_OPTIONS} options")
    if any(not _has_text(o) for o in item.options):
        errors.append("every option needs text in at least one locale")
    kind = interaction_kind(item)
    if kind == CHOOSE:
        if len(item.options) < 2:
            errors.append("a choose item needs at least 2 options")
        if item.type is ItemType.TRUE_FALSE and len(item.options) != 2:
            errors.append("a true/false item has exactly 2 options")
        if "correct_option" not in item.answer_key:
            errors.append("a choose item needs answer_key.correct_option")
    errors.extend(answer_key_errors(item))
    return errors


def entry_errors(section: str, value: Any) -> list[str]:
    """Why ``value`` may not be written to ``section`` of a draft (empty = it may)."""
    expected = SECTION_TYPES.get(section)
    if expected is None:
        return [f"unknown section {section!r} (one of {', '.join(SECTIONS)})"]
    if not isinstance(value, expected):
        return [f"{section} holds {expected.__name__} entries"]
    if isinstance(value, AssessmentItem):
        return item_errors(value)
    if isinstance(value, MediaRef):
        return [] if value.media_id.strip() else ["media_id is required"]
    if isinstance(value, Hint):
        return [] if _has_text(value.hint) else ["the hint needs text in at least one locale"]
    if isinstance(value, Misconception):
        if not (_has_text(value.misconception) and _has_text(value.correction)):
            return ["a misconception needs both the misconception and its correction"]
        return []
    if isinstance(value, RemediationRoute):
        if not (value.signal.strip() and value.remediation_ref.strip()):
            return ["a remediation route needs a signal and a remediation_ref"]
        return []
    if isinstance(value, WorkedExample):
        if not _has_text(value.prompt):
            return ["a worked example needs a prompt"]
        if any(not _has_text(s) for s in value.steps):
            return ["every worked-example step needs text"]
        return []
    return []


def item_ids(lesson: Lesson) -> set[str]:
    """Every assessment item id in the lesson (ids are unique within a lesson)."""
    ids = {i.item_id for name in ITEM_SECTIONS for i in getattr(lesson, name)}
    ids |= {i.item_id for i in (*lesson.assessment.formative, *lesson.assessment.summative)}
    return ids


__all__ = [
    "ITEM_SECTIONS",
    "MAX_ENTRIES_PER_SECTION",
    "SECTIONS",
    "SECTION_TYPES",
    "entry_errors",
    "item_errors",
    "item_ids",
]
