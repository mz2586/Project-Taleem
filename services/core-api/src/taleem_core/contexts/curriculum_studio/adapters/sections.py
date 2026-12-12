"""Request bodies for a draft's list sections, and their conversion to domain values.

One entry of a section (``/v1/studio/lessons/{id}/sections/{section}``) is sent as JSON; the model
for the section checks its shape, and ``to_entry`` turns it into the domain value with every
localized text checked against the lesson's curriculum pack. The authoring rules themselves
(answer-key shapes, registered diagrams, unique item ids) are the service's and the domain's.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ....platform.errors import Problem
from ..domain.assessment import AssessmentItem, Competency, ItemType
from ..domain.content import Hint, LocalizedText, MediaRef, Misconception, WorkedExample
from ..domain.lesson import RemediationRoute
from .views import LocaleError, localized_map

MAX_TEXT = 4000  # characters per locale of one localized text
_ITEM_ID = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"

Localized = dict[str, str]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HintIn(_Strict):
    trigger: str = Field(default="", max_length=64)
    hint: Localized


class ItemIn(_Strict):
    """An assessment item (activities, practice questions, homework, challenge problems).

    ``answer_key`` follows ITEM_INTERACTION_CONTRACT §1. On replace, omitting ``answer_key``
    keeps the stored key (with its accepted variants and marking guidance).
    """

    item_id: str | None = Field(default=None, pattern=_ITEM_ID)
    type: str = Field(min_length=1, max_length=32)
    objective_ref: str = Field(min_length=1, max_length=64)
    competency: str = Field(default="knowledge", max_length=32)
    stem: Localized
    options: list[Localized] = Field(default_factory=list, max_length=12)
    answer_key: dict[str, Any] | None = None
    accepted_variants: list[str] | None = Field(default=None, max_length=20)
    auto_marking_guidance: str | None = Field(default=None, max_length=2000)
    mentor_review_guidance: str = Field(default="", max_length=2000)
    hints: list[HintIn] = Field(default_factory=list, max_length=10)
    explanation: Localized = Field(default_factory=dict)


class VisualIn(_Strict):
    """A diagram: the id (or storage key) of an asset registered with POST /v1/studio/media."""

    media_id: str = Field(min_length=1, max_length=200)
    alt_text: Localized = Field(default_factory=dict)


class MisconceptionIn(_Strict):
    misconception: Localized
    correction: Localized


class RemediationIn(_Strict):
    signal: str = Field(min_length=1, max_length=200)
    remediation_ref: str = Field(min_length=1, max_length=128)


class WorkedExampleIn(_Strict):
    prompt: Localized
    steps: list[Localized] = Field(default_factory=list, max_length=20)


SECTION_MODELS: dict[str, type[BaseModel]] = {
    "visual_concepts": VisualIn,
    "interactive_activities": ItemIn,
    "practice_questions": ItemIn,
    "homework": ItemIn,
    "challenge_problems": ItemIn,
    "hints": HintIn,
    "common_misconceptions": MisconceptionIn,
    "adaptive_remediation": RemediationIn,
    "worked_examples": WorkedExampleIn,
}

_ID_PREFIX = {
    "interactive_activities": "act",
    "practice_questions": "pq",
    "homework": "hw",
    "challenge_problems": "ch",
}


def _bad(code: str, detail: str) -> Problem:
    return Problem(422, code, "Invalid section entry", detail)


class _Converter:
    def __init__(self, pack_id: str) -> None:
        self.pack_id = pack_id

    def text(self, raw: Localized, field: str) -> LocalizedText:
        try:
            mapped = localized_map(raw, self.pack_id, field)
        except LocaleError as exc:
            raise Problem(422, "BAD_LOCALE", "Invalid locale", str(exc)) from exc
        out = {loc: v.strip() for loc, v in mapped.items() if v.strip()}
        if any(len(v) > MAX_TEXT for v in out.values()):
            raise _bad("BAD_SECTION_ENTRY", f"{field}: at most {MAX_TEXT} characters per locale")
        return LocalizedText(text=out)

    def hint(self, h: HintIn, field: str) -> Hint:
        return Hint(trigger=h.trigger.strip() or "on_request", hint=self.text(h.hint, field))

    def item(self, body: ItemIn, section: str) -> AssessmentItem:
        try:
            item_type = ItemType(body.type)
            competency = Competency(body.competency)
        except ValueError as exc:
            raise _bad("BAD_SECTION_ENTRY", str(exc)) from exc
        item_id = body.item_id or f"{_ID_PREFIX[section]}-{uuid.uuid4().hex[:10]}"
        return AssessmentItem(
            item_id=item_id,
            type=item_type,
            objective_ref=body.objective_ref.strip(),
            competency=competency,
            stem=self.text(body.stem, "stem"),
            answer_key=dict(body.answer_key or {}),
            accepted_variants=[v.strip() for v in body.accepted_variants or [] if v.strip()],
            options=[self.text(o, "options") for o in body.options],
            auto_marking_guidance=(body.auto_marking_guidance or "").strip(),
            mentor_review_guidance=body.mentor_review_guidance.strip(),
            hints=[self.hint(h, "hints") for h in body.hints],
            explanation=self.text(body.explanation, "explanation"),
        )


def parse_entry(section: str, raw: dict[str, Any]) -> BaseModel:
    """The section's request model, or a 422 naming what is wrong with the body."""
    model = SECTION_MODELS[section]
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'body'}: {e['msg']}" for e in exc.errors()
        )
        raise _bad("BAD_SECTION_ENTRY", problems) from exc


def to_entry(section: str, body: BaseModel, pack_id: str) -> Any:
    """The domain value for ``body`` (an item without ``answer_key`` gets an empty one; on
    replace the caller asks the service to keep the stored key, see ``keeps_answer_key``)."""
    c = _Converter(pack_id)
    if isinstance(body, ItemIn):
        return c.item(body, section)
    if isinstance(body, VisualIn):
        return MediaRef(
            media_id=body.media_id.strip(), kind="", alt_text=c.text(body.alt_text, "alt_text")
        )
    if isinstance(body, HintIn):
        return c.hint(body, "hint")
    if isinstance(body, MisconceptionIn):
        return Misconception(
            misconception=c.text(body.misconception, "misconception"),
            correction=c.text(body.correction, "correction"),
        )
    if isinstance(body, RemediationIn):
        return RemediationRoute(
            signal=body.signal.strip(), remediation_ref=body.remediation_ref.strip()
        )
    if isinstance(body, WorkedExampleIn):
        return WorkedExample(
            prompt=c.text(body.prompt, "prompt"), steps=[c.text(s, "steps") for s in body.steps]
        )
    raise TypeError(f"no conversion for {type(body).__name__}")


def keeps_answer_key(body: BaseModel) -> bool:
    return isinstance(body, ItemIn) and body.answer_key is None


__all__ = ["SECTION_MODELS", "keeps_answer_key", "parse_entry", "to_entry"]
