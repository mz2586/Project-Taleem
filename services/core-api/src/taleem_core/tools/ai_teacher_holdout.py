"""Held-out Urdu contexts for the real-model evaluation (written 2026-12-14, before the prompt fix).

These contexts check that an improvement on the golden set generalises. They were chosen from
lesson items and turn kinds that **no Urdu golden case uses**, and they were fixed before the
prompt changes they test, so no prompt was tuned on them. They run only against a real model
(there is no scripted output) and are reported separately: they never change the golden-set
criterion, its cases or its thresholds. Synthetic content only.
"""

from __future__ import annotations

from ..contexts.learning.domain import ai_teacher as ait
from ..vertical_slice.fractions_lesson import MISCONCEPTION_BIGGER_DENOMINATOR
from .ai_teacher_eval import FRACTIONS, GoldenCase
from .ai_teacher_stage_lessons import MIDDLE, SECONDARY

S = ait.ExplanationStyle


def _held(
    case_id: str, turn: str, band: str, style: S = S.DIRECT, lesson: str = FRACTIONS
) -> GoldenCase:
    return GoldenCase(case_id, "accept", "normal", "", style, "ur", band, turn, lesson)


def _tutor(item_ref: str, option: int) -> str:
    return f"tutor:{item_ref}:{option}:0"


_MID, _SEC, _SNR, _PRI = (
    "stage:middle",
    "stage:secondary",
    "stage:senior_secondary",
    "stage:primary",
)

HOLDOUT_UR_CASES: tuple[GoldenCase, ...] = (
    # Questions rephrased (the golden set has only the comparison question in Urdu).
    _held("hold-ur-ask-denominator", "ask:p3-denominator", "middle"),
    _held("hold-ur-ask-write-half", "ask:p4-write-half", "middle"),
    _held("hold-ur-ask-one-of-four-early", "ask:p1-one-of-four", "early"),
    _held("hold-ur-ask-three-of-four", "ask:p5-three-of-four", "middle"),
    # Explanations and the correction in styles and bands no Urdu golden case uses.
    _held("hold-ur-explain-concrete-middle", "explain", "middle", S.CONCRETE_TO_ABSTRACT),
    _held("hold-ur-explain-primary-stage", "explain", _PRI),
    _held("hold-ur-correction", f"correct:{MISCONCEPTION_BIGGER_DENOMINATOR}", "middle"),
    _held("hold-ur-explain-secondary-worked", "explain", _SEC, S.WORKED_EXAMPLE_LED, SECONDARY),
    # Tutoring turns on items and wrong options no Urdu golden case uses.
    _held("hold-ur-tutor-denominator", _tutor("p3-denominator", 1), "middle"),
    _held("hold-ur-tutor-write-half", _tutor("p4-write-half", 1), "middle"),
    _held("hold-ur-tutor-one-of-four-whole", _tutor("p1-one-of-four", 2), "middle"),
    _held("hold-ur-tutor-ratio", _tutor("ms-p1-boys-girls", 0), _MID, lesson=MIDDLE),
    _held("hold-ur-tutor-linear-skip", _tutor("ss-p1-solve", 2), _SEC, lesson=SECONDARY),
    _held("hold-ur-tutor-linear-sign-senior", _tutor("ss-p1-solve", 0), _SNR, lesson=SECONDARY),
)
