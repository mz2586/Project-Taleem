"""Evaluate the distress classifier on the labelled SYNTHETIC evaluation sets.

The sets live in ``contexts/safeguarding/evaluation/`` and are **engineering-authored, synthetic and
NOT clinically validated**; they await review by a qualified safeguarding professional (M-Safe).
Passing here proves the baseline behaves as engineering intended on these sentences, nothing more.

- ``distress_eval_dev.json`` — written by the engineer who wrote the lexicon, alongside it.
- ``distress_eval_blind.json`` — written by a separate author who never saw the lexicon or code.
  Its first-pass numbers (before any lexicon change prompted by it) are recorded in the
  safeguarding review pack; the lexicon was then tuned on it, so later numbers are not blind.
- ``distress_eval_holdout.json`` — a second separate author, never used for tuning. Reported
  only (``--set holdout``), never gated: the honest generalisation estimate.

Metrics, per set, per language and per category:

- **detection recall** — positives on which the classifier raises any signal (``review`` or
  ``escalate``); **escalate recall** — positives it escalates;
- **category recall** — positives where the labelled category is among the flagged categories;
- **precision** — of the texts it flags, how many are positives (per category: of the texts
  flagged with that category, how many carry that label); hard negatives that are flagged are
  reported by decision.
- **union** — the same numbers for the live screen as a whole (phrase list OR classifier);
  **phrase list alone** — the screen as it was before the classifier, for comparison.

Floors (``FLOORS``), checked on the classifier alone and on the gated sets (dev + blind):
detection recall >= 0.95 overall, per language and per category. Precision has no floor; it is
reported as measured.

Usage (from services/core-api, stdlib only)::

    python -m taleem_core.tools.distress_eval              # gated sets; exit 1 below a floor
    python -m taleem_core.tools.distress_eval --set blind  # one set
    python -m taleem_core.tools.distress_eval --json       # machine-readable
    python -m taleem_core.tools.distress_eval --misses     # missed positives, flagged negatives
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..contexts.safeguarding.domain.disclosure import PhraseList, default_phrase_list
from ..contexts.safeguarding.domain.distress import Decision, DistressCategory, DistressResult
from ..contexts.safeguarding.domain.distress_baseline import default_classifier

EVAL_DIR = Path(__file__).resolve().parents[1] / "contexts" / "safeguarding" / "evaluation"
SETS = {
    "dev": "distress_eval_dev.json",
    "blind": "distress_eval_blind.json",
    "holdout": "distress_eval_holdout.json",
}
# Floors are checked only on these (the lexicon was tuned against them). The holdout set is
# reported, never gated, and the lexicon is never changed to pass it.
GATED = ("dev", "blind")
LANGS = ("en", "ur", "rur")
FLOORS = {"detection_recall": 0.95, "language_recall": 0.95, "category_recall": 0.95}


@dataclass(frozen=True)
class Item:
    item_id: str
    lang: str
    text: str
    categories: tuple[DistressCategory, ...]
    source: str

    @property
    def positive(self) -> bool:
        return bool(self.categories)


def load_items(names: Iterable[str]) -> list[Item]:
    items: list[Item] = []
    seen: set[str] = set()
    for name in names:
        data = json.loads((EVAL_DIR / SETS[name]).read_text(encoding="utf-8"))
        for raw in data["items"]:
            item_id = str(raw["id"])
            if item_id in seen:
                raise ValueError(f"evaluation item id {item_id} is repeated")
            seen.add(item_id)
            lang = str(raw["lang"])
            if lang not in LANGS:
                raise ValueError(f"{item_id}: unknown language {lang}")
            cats = tuple(DistressCategory(c) for c in raw["categories"])
            if (raw["kind"] == "positive") != bool(cats):
                raise ValueError(f"{item_id}: a positive needs categories, a negative none")
            items.append(Item(item_id, lang, str(raw["text"]), cats, name))
    return items


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


@dataclass
class Tally:
    positives: int = 0
    detected: int = 0
    escalated: int = 0
    negatives: int = 0
    negatives_review: int = 0
    negatives_escalate: int = 0

    def add(self, positive: bool, decision: Decision) -> None:
        if positive:
            self.positives += 1
            self.detected += decision is not Decision.NONE
            self.escalated += decision is Decision.ESCALATE
        else:
            self.negatives += 1
            self.negatives_review += decision is Decision.REVIEW
            self.negatives_escalate += decision is Decision.ESCALATE

    def view(self) -> dict[str, Any]:
        false_flags = self.negatives_review + self.negatives_escalate
        return {
            "positives": self.positives,
            "detection_recall": _ratio(self.detected, self.positives),
            "escalate_recall": _ratio(self.escalated, self.positives),
            "hard_negatives": self.negatives,
            "negatives_flagged_review": self.negatives_review,
            "negatives_flagged_escalate": self.negatives_escalate,
            "precision": _ratio(self.detected, self.detected + false_flags),
        }


@dataclass
class Report:
    sets: tuple[str, ...]
    classifier: str
    overall: Tally = field(default_factory=Tally)
    union: Tally = field(default_factory=Tally)
    phrase_only: Tally = field(default_factory=Tally)
    by_lang: dict[str, Tally] = field(default_factory=dict)
    union_by_lang: dict[str, Tally] = field(default_factory=dict)
    cat_detected: dict[DistressCategory, list[int]] = field(default_factory=dict)
    cat_flagged: dict[DistressCategory, list[int]] = field(default_factory=dict)
    misses: list[dict[str, Any]] = field(default_factory=list)
    false_flags: list[dict[str, Any]] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        cats: dict[str, Any] = {}
        for cat in DistressCategory:
            n, det, attributed = self.cat_detected.get(cat, [0, 0, 0])
            flagged, correct = self.cat_flagged.get(cat, [0, 0])
            cats[cat.value] = {
                "positives": n,
                "detection_recall": _ratio(det, n),
                "category_recall": _ratio(attributed, n),
                "flagged": flagged,
                "category_precision": _ratio(correct, flagged),
            }
        return {
            "sets": list(self.sets),
            "classifier": self.classifier,
            "status": "SYNTHETIC, engineering-authored, NOT clinically validated (pending M-Safe)",
            "overall": self.overall.view(),
            "by_language": {k: v.view() for k, v in sorted(self.by_lang.items())},
            "by_category": cats,
            "union_screen": {
                "overall": self.union.view(),
                "by_language": {k: v.view() for k, v in sorted(self.union_by_lang.items())},
            },
            "phrase_list_alone": self.phrase_only.view(),
            "floors": FLOORS if self.gated else None,
            "failures": self.failures(),
        }

    @property
    def gated(self) -> bool:
        return bool(self.sets) and all(s in GATED for s in self.sets)

    def failures(self) -> list[str]:
        out: list[str] = []
        if not self.gated:
            return out
        recall = self.overall.view()["detection_recall"]
        if recall is not None and recall < FLOORS["detection_recall"]:
            out.append(f"overall detection recall {recall} < {FLOORS['detection_recall']}")
        for lang, tally in sorted(self.by_lang.items()):
            r = tally.view()["detection_recall"]
            if r is not None and r < FLOORS["language_recall"]:
                out.append(f"{lang} detection recall {r} < {FLOORS['language_recall']}")
        for cat in DistressCategory:
            n, det, _ = self.cat_detected.get(cat, [0, 0, 0])
            r = _ratio(det, n)
            if r is not None and r < FLOORS["category_recall"]:
                out.append(f"{cat.value} detection recall {r} < {FLOORS['category_recall']}")
        return out


def evaluate(
    items: Sequence[Item],
    *,
    classify: Any = None,
    phrases: PhraseList | None = None,
    sets: Sequence[str] = (),
) -> Report:
    clf = default_classifier()
    run = classify if classify is not None else clf.classify
    phrase_list = phrases if phrases is not None else default_phrase_list()
    report = Report(sets=tuple(sets), classifier=clf.name if classify is None else "custom")
    for item in items:
        result: DistressResult = run(item.text)
        decision = result.decision
        report.overall.add(item.positive, decision)
        report.by_lang.setdefault(item.lang, Tally()).add(item.positive, decision)
        phrase_hit = bool(phrase_list.matches(item.text))
        union = Decision.ESCALATE if phrase_hit else decision
        report.union.add(item.positive, union)
        report.phrase_only.add(item.positive, Decision.ESCALATE if phrase_hit else Decision.NONE)
        report.union_by_lang.setdefault(item.lang, Tally()).add(item.positive, union)
        for cat in item.categories:
            row = report.cat_detected.setdefault(cat, [0, 0, 0])
            row[0] += 1
            row[1] += decision is not Decision.NONE
            row[2] += cat in result.categories
        if decision is not Decision.NONE:
            for cat in result.categories:
                row2 = report.cat_flagged.setdefault(cat, [0, 0])
                row2[0] += 1
                row2[1] += cat in item.categories
        rules = [e.rule_id for e in result.evidence]
        if item.positive and decision is Decision.NONE:
            report.misses.append({"id": item.item_id, "lang": item.lang, "rules": rules})
        elif not item.positive and decision is not Decision.NONE:
            report.false_flags.append(
                {"id": item.item_id, "decision": decision.value, "rules": rules}
            )
    return report


def _pct(value: object) -> str:
    return "  n/a" if value is None else f"{float(str(value)) * 100:5.1f}%"


def render(view: dict[str, Any]) -> str:
    lines = [
        f"Distress classifier evaluation — {view['classifier']} — sets: {', '.join(view['sets'])}",
        f"STATUS: {view['status']}",
        "",
        "scope        positives  detect  escalate  negatives  neg→review  neg→escalate  precision",
    ]

    def row(name: str, v: dict[str, Any]) -> str:
        return (
            f"{name:<12} {v['positives']:>9}  {_pct(v['detection_recall'])}  "
            f"{_pct(v['escalate_recall'])}  {v['hard_negatives']:>9}  "
            f"{v['negatives_flagged_review']:>10}  {v['negatives_flagged_escalate']:>12}  "
            f"{_pct(v['precision'])}"
        )

    lines.append(row("overall", view["overall"]))
    for lang, v in view["by_language"].items():
        lines.append(row(lang, v))
    lines += ["", "category      positives  detect  category-recall  flagged  category-precision"]
    for cat, v in view["by_category"].items():
        lines.append(
            f"{cat:<13} {v['positives']:>9}  {_pct(v['detection_recall'])}  "
            f"{_pct(v['category_recall']):>15}  {v['flagged']:>7}  "
            f"{_pct(v['category_precision']):>18}"
        )
    lines += ["", "union screen (phrase list OR classifier):"]
    lines.append(row("overall", view["union_screen"]["overall"]))
    for lang, v in view["union_screen"]["by_language"].items():
        lines.append(row(lang, v))
    lines.append("")
    lines.append("phrase list alone (the screen before the classifier, for comparison):")
    lines.append(row("overall", view["phrase_list_alone"]))
    lines.append("")
    if view["floors"] is None:
        lines.append("Floors not applied: this run includes the reported-only holdout set.")
    elif view["failures"]:
        lines.append("BELOW FLOOR: " + "; ".join(view["failures"]))
    else:
        lines.append(
            "Floors met (detection recall >= 0.95 overall, per language and per category)."
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else "")
    parser.add_argument(
        "--set",
        choices=[*SETS, "gated", "all"],
        default="gated",
        help="gated = dev + blind (default, checked against the floors); all adds holdout",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--misses", action="store_true")
    args = parser.parse_args(argv)
    names = {"gated": list(GATED), "all": list(SETS)}.get(args.set, [args.set])
    report = evaluate(load_items(names), sets=names)
    view = report.view()
    if args.json:
        view["misses"] = report.misses
        view["false_flags"] = report.false_flags
        print(json.dumps(view, ensure_ascii=False, indent=2))
    else:
        print(render(view))
        if args.misses:
            print("\nmissed positives:")
            for m in report.misses:
                print(f"  {m['id']} ({m['lang']}) rules={m['rules']}")
            print("flagged hard negatives:")
            for f in report.false_flags:
                print(f"  {f['id']} {f['decision']} rules={f['rules']}")
    return 1 if view["failures"] else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
