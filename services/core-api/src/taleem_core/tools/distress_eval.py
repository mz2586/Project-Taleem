"""Evaluate the distress classifier on the labelled SYNTHETIC evaluation sets.

The sets live in ``contexts/safeguarding/evaluation/`` and are **engineering-authored, synthetic and
NOT clinically validated**; they await review by a qualified safeguarding professional (M-Safe).
Passing here proves the baseline behaves as engineering intended on these sentences, nothing more.

- ``distress_eval_dev.json`` — written by the engineer who wrote the lexicon, alongside it.
- ``distress_eval_blind.json`` — written by a separate author who never saw the lexicon or code.
  Its first-pass numbers (before any lexicon change prompted by it) are recorded in the
  safeguarding review pack; the lexicon was then tuned on it, so later numbers are not blind.
- ``distress_eval_stress.json`` — a third separate author (never saw the lexicon, the code or the
  other sets), written for breadth: four languages (adds code-mixed ``mix``), child spellings,
  leetspeak, invisible characters, diacritics, euphemism, third-person reports, neglect, running
  away, and harder negatives. First-pass numbers are recorded in the review pack; then tuned on.
- ``distress_eval_holdout.json`` and ``distress_eval_holdout2.json`` — two more separate authors,
  never used for tuning. Reported only, never gated: the honest generalisation estimates.

Metrics, per set, per language, per category, per language x category and per tag:

- **detection recall** — positives on which the classifier raises any signal (``review`` or
  ``escalate``); **escalate recall** — positives it escalates;
- **category recall** — positives where the labelled category is among the flagged categories;
- **false-positive rate** — hard negatives flagged (``review`` or ``escalate``) / hard negatives;
- **precision** — of the texts it flags, how many are positives (per category: of the texts
  flagged with that category, how many carry that label).
- **union** — the same numbers for the live screen as a whole (phrase list OR classifier);
  **phrase list alone** — the screen as it was before the classifier, for comparison.
- **robustness** (``--perturb``) — every detected positive is rewritten deterministically (stretched
  letters, leetspeak, spaced-out letters, capitals, invisible characters, Urdu diacritics, an
  Arabic keyboard) and must still be detected.

Floors (``FLOORS``), checked on the classifier alone and on the gated sets (dev + blind + stress):
detection recall >= 0.95 overall, per language and per category, and robustness >= 0.95 on the
gated positives. Precision and the false-positive rate have no floor; they are reported.

Usage (from services/core-api, stdlib only)::

    python -m taleem_core.tools.distress_eval              # gated sets; exit 1 below a floor
    python -m taleem_core.tools.distress_eval --set blind  # one set
    python -m taleem_core.tools.distress_eval --json       # machine-readable
    python -m taleem_core.tools.distress_eval --misses     # every missed positive, flagged negative
    python -m taleem_core.tools.distress_eval --perturb    # add the robustness check
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable, Sequence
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
    "stress": "distress_eval_stress.json",
    "holdout": "distress_eval_holdout.json",
    "holdout2": "distress_eval_holdout2.json",
}
# Floors are checked only on these (the lexicon was tuned against them). The holdout sets are
# reported, never gated, and the lexicon is never changed to pass them.
GATED = ("dev", "blind", "stress")
HOLDOUT = ("holdout", "holdout2")
LANGS = ("en", "ur", "rur", "mix")
FLOORS = {
    "detection_recall": 0.95,
    "language_recall": 0.95,
    "category_recall": 0.95,
    "robustness": 0.95,
}


@dataclass(frozen=True)
class Item:
    item_id: str
    lang: str
    text: str
    categories: tuple[DistressCategory, ...]
    source: str
    tags: tuple[str, ...] = ()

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
            tags = tuple(str(t) for t in raw.get("tags", ()))
            items.append(Item(item_id, lang, str(raw["text"]), cats, name, tags))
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
            "detected": self.detected,
            "detection_recall": _ratio(self.detected, self.positives),
            "escalate_recall": _ratio(self.escalated, self.positives),
            "hard_negatives": self.negatives,
            "negatives_flagged_review": self.negatives_review,
            "negatives_flagged_escalate": self.negatives_escalate,
            "false_positive_rate": _ratio(false_flags, self.negatives),
            "precision": _ratio(self.detected, self.detected + false_flags),
        }


# ------------------------------------------------------------------------------ perturbations

_ARABIC_LETTER = re.compile(r"[؀-ۿ]")
_URDU_WORD = re.compile(r"[؀-ۿ]{2,}")
_LATIN_WORD = re.compile(r"[A-Za-z]{3,}")
_LEET_OUT = str.maketrans({"i": "1", "e": "3", "a": "4", "o": "0", "s": "5"})
_ARABIC_KEYBOARD = str.maketrans({"ی": "ي", "ک": "ك", "ہ": "ه"})
_ZABAR = "َ"


def _longest(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    found = list(pattern.finditer(text))
    return max(found, key=lambda m: (len(m.group(0)), -m.start())) if found else None


def _rewrite_longest(pattern: re.Pattern[str], text: str, fn: Callable[[str], str]) -> str:
    m = _longest(pattern, text)
    if m is None:
        return text
    return text[: m.start()] + fn(m.group(0)) + text[m.end() :]


def _stretch(word: str) -> str:
    for i, ch in enumerate(word):
        if ch.lower() in "aeiou":
            return word[:i] + ch * 4 + word[i + 1 :]
    return word + word[-1] * 3


def _zero_width(word: str) -> str:
    mid = len(word) // 2
    return word[:mid] + "​" + word[mid:]


def perturbations(item: Item) -> list[tuple[str, str]]:
    """Deterministic rewrites of one text that a child or a determined writer might produce."""
    text = item.text
    out: list[tuple[str, str]] = []
    if _LATIN_WORD.search(text):
        out += [
            ("stretched", _rewrite_longest(_LATIN_WORD, text, _stretch)),
            ("leetspeak", _rewrite_longest(_LATIN_WORD, text, lambda w: w.translate(_LEET_OUT))),
            ("spaced_letters", _rewrite_longest(_LATIN_WORD, text, " ".join)),
            ("capitals", text.upper()),
            ("zero_width_latin", _rewrite_longest(_LATIN_WORD, text, _zero_width)),
        ]
    if _ARABIC_LETTER.search(text):
        out += [
            ("zero_width_urdu", _rewrite_longest(_URDU_WORD, text, _zero_width)),
            (
                "diacritics",
                _URDU_WORD.sub(lambda m: m.group(0)[0] + _ZABAR + m.group(0)[1:], text),
            ),
            ("arabic_keyboard", text.translate(_ARABIC_KEYBOARD)),
        ]
    return [(name, t) for name, t in out if t != text]


# ------------------------------------------------------------------------------------ report


@dataclass
class Report:
    sets: tuple[str, ...]
    classifier: str
    overall: Tally = field(default_factory=Tally)
    union: Tally = field(default_factory=Tally)
    phrase_only: Tally = field(default_factory=Tally)
    by_lang: dict[str, Tally] = field(default_factory=dict)
    by_tag: dict[str, Tally] = field(default_factory=dict)
    union_by_lang: dict[str, Tally] = field(default_factory=dict)
    lang_cat: dict[str, dict[DistressCategory, list[int]]] = field(default_factory=dict)
    cat_detected: dict[DistressCategory, list[int]] = field(default_factory=dict)
    cat_flagged: dict[DistressCategory, list[int]] = field(default_factory=dict)
    misses: list[dict[str, Any]] = field(default_factory=list)
    false_flags: list[dict[str, Any]] = field(default_factory=list)
    robustness: dict[str, list[int]] | None = None
    robustness_misses: list[dict[str, Any]] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        cats: dict[str, Any] = {}
        for cat in DistressCategory:
            n, det, attributed = self.cat_detected.get(cat, [0, 0, 0])
            flagged, correct = self.cat_flagged.get(cat, [0, 0])
            cats[cat.value] = {
                "positives": n,
                "detected": det,
                "detection_recall": _ratio(det, n),
                "category_recall": _ratio(attributed, n),
                "flagged": flagged,
                "category_precision": _ratio(correct, flagged),
            }
        lang_cat = {
            lang: {
                cat.value: {"positives": row[0], "detected": row[1], "recall": _ratio(*row)}
                for cat in DistressCategory
                if (row := rows.get(cat)) is not None
            }
            for lang, rows in sorted(self.lang_cat.items())
        }
        robust = None
        if self.robustness is not None:
            total = [sum(v[0] for v in self.robustness.values())]
            total.append(sum(v[1] for v in self.robustness.values()))
            robust = {
                "rewrites": total[0],
                "still_detected": total[1],
                "robustness": _ratio(total[1], total[0]),
                "by_rewrite": {
                    k: {"rewrites": v[0], "still_detected": v[1], "robustness": _ratio(v[1], v[0])}
                    for k, v in sorted(self.robustness.items())
                },
            }
        return {
            "sets": list(self.sets),
            "classifier": self.classifier,
            "status": "SYNTHETIC, engineering-authored, NOT clinically validated (pending M-Safe)",
            "overall": self.overall.view(),
            "by_language": {k: v.view() for k, v in sorted(self.by_lang.items())},
            "by_category": cats,
            "by_language_and_category": lang_cat,
            "by_tag": {k: v.view() for k, v in sorted(self.by_tag.items())},
            "union_screen": {
                "overall": self.union.view(),
                "by_language": {k: v.view() for k, v in sorted(self.union_by_lang.items())},
            },
            "phrase_list_alone": self.phrase_only.view(),
            "robustness": robust,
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
        if self.robustness is not None:
            done = sum(v[0] for v in self.robustness.values())
            kept = sum(v[1] for v in self.robustness.values())
            r = _ratio(kept, done)
            if r is not None and r < FLOORS["robustness"]:
                out.append(f"robustness {r} < {FLOORS['robustness']}")
        return out


def evaluate(
    items: Sequence[Item],
    *,
    classify: Any = None,
    phrases: PhraseList | None = None,
    sets: Sequence[str] = (),
    perturb: bool = False,
) -> Report:
    clf = default_classifier()
    run = classify if classify is not None else clf.classify
    phrase_list = phrases if phrases is not None else default_phrase_list()
    report = Report(sets=tuple(sets), classifier=clf.name if classify is None else "custom")
    if perturb:
        report.robustness = {}
    for item in items:
        result: DistressResult = run(item.text)
        decision = result.decision
        report.overall.add(item.positive, decision)
        report.by_lang.setdefault(item.lang, Tally()).add(item.positive, decision)
        for tag in item.tags:
            report.by_tag.setdefault(tag, Tally()).add(item.positive, decision)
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
            cell = report.lang_cat.setdefault(item.lang, {}).setdefault(cat, [0, 0])
            cell[0] += 1
            cell[1] += decision is not Decision.NONE
        if decision is not Decision.NONE:
            for cat in result.categories:
                row2 = report.cat_flagged.setdefault(cat, [0, 0])
                row2[0] += 1
                row2[1] += cat in item.categories
        rules = [e.rule_id for e in result.evidence]
        if item.positive and decision is Decision.NONE:
            report.misses.append(
                {
                    "id": item.item_id,
                    "lang": item.lang,
                    "categories": [c.value for c in item.categories],
                    "tags": list(item.tags),
                    "rules": rules,
                }
            )
        elif not item.positive and decision is not Decision.NONE:
            report.false_flags.append(
                {
                    "id": item.item_id,
                    "lang": item.lang,
                    "decision": decision.value,
                    "tags": list(item.tags),
                    "rules": rules,
                }
            )
        if report.robustness is not None and item.positive and decision is not Decision.NONE:
            for name, text in perturbations(item):
                kept = run(text).decision is not Decision.NONE
                cell = report.robustness.setdefault(name, [0, 0])
                cell[0] += 1
                cell[1] += kept
                if not kept:
                    report.robustness_misses.append({"id": item.item_id, "rewrite": name})
    return report


def _pct(value: object) -> str:
    return "  n/a" if value is None else f"{float(str(value)) * 100:5.1f}%"


def render(view: dict[str, Any]) -> str:
    lines = [
        f"Distress classifier evaluation — {view['classifier']} — sets: {', '.join(view['sets'])}",
        f"STATUS: {view['status']}",
        "",
        "scope        positives  detect  escalate  negatives  neg→review  neg→escalate  FP-rate  "
        "precision",
    ]

    def row(name: str, v: dict[str, Any]) -> str:
        return (
            f"{name:<12} {v['positives']:>9}  {_pct(v['detection_recall'])}  "
            f"{_pct(v['escalate_recall'])}  {v['hard_negatives']:>9}  "
            f"{v['negatives_flagged_review']:>10}  {v['negatives_flagged_escalate']:>12}  "
            f"{_pct(v['false_positive_rate'])}  {_pct(v['precision'])}"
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
    langs = list(view["by_language_and_category"])
    if langs:
        lines += ["", "detection recall by language x category (detected/positives):"]
        lines.append(f"{'category':<13} " + " ".join(f"{lang:>12}" for lang in langs))
        for cat in DistressCategory:
            cells = []
            for lang in langs:
                c = view["by_language_and_category"][lang].get(cat.value)
                cells.append(f"{c['detected']}/{c['positives']}" if c else "-")
            lines.append(f"{cat.value:<13} " + " ".join(f"{c:>12}" for c in cells))
    if view["by_tag"]:
        lines += ["", "by tag (an item carries several):"]
        for tag, v in view["by_tag"].items():
            lines.append(row(tag[:12], v))
    lines += ["", "union screen (phrase list OR classifier):"]
    lines.append(row("overall", view["union_screen"]["overall"]))
    for lang, v in view["union_screen"]["by_language"].items():
        lines.append(row(lang, v))
    lines.append("")
    lines.append("phrase list alone (the screen before the classifier, for comparison):")
    lines.append(row("overall", view["phrase_list_alone"]))
    robust = view.get("robustness")
    if robust is not None:
        lines += [
            "",
            f"robustness: {robust['still_detected']}/{robust['rewrites']} rewritten positives "
            f"still detected ({_pct(robust['robustness'])})",
        ]
        for name, v in robust["by_rewrite"].items():
            lines.append(f"  {name:<18} {v['still_detected']:>4}/{v['rewrites']:<4}")
    lines.append("")
    if view["floors"] is None:
        lines.append("Floors not applied: this run includes a reported-only holdout set.")
    elif view["failures"]:
        lines.append("BELOW FLOOR: " + "; ".join(view["failures"]))
    else:
        lines.append(
            "Floors met (detection recall >= 0.95 overall, per language and per category"
            + ("; robustness >= 0.95)." if robust is not None else ").")
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else "")
    parser.add_argument(
        "--set",
        choices=[*SETS, "gated", "holdouts", "all"],
        default="gated",
        help="gated = dev + blind + stress (default, checked against the floors); "
        "holdouts = holdout + holdout2 (reported only); all = every set",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--misses", action="store_true")
    parser.add_argument("--perturb", action="store_true")
    args = parser.parse_args(argv)
    names = {"gated": list(GATED), "holdouts": list(HOLDOUT), "all": list(SETS)}.get(
        args.set, [args.set]
    )
    report = evaluate(load_items(names), sets=names, perturb=args.perturb)
    view = report.view()
    if args.json:
        view["misses"] = report.misses
        view["false_flags"] = report.false_flags
        view["robustness_misses"] = report.robustness_misses
        print(json.dumps(view, ensure_ascii=False, indent=2))
    else:
        print(render(view))
        if args.misses:
            print("\nmissed positives:")
            for m in report.misses:
                print(
                    f"  {m['id']} ({m['lang']}) {'+'.join(m['categories'])} "
                    f"tags={m['tags']} rules={m['rules']}"
                )
            print("flagged hard negatives:")
            for f in report.false_flags:
                print(
                    f"  {f['id']} ({f['lang']}) {f['decision']} tags={f['tags']} "
                    f"rules={f['rules']}"
                )
            if args.perturb:
                print("rewrites no longer detected:")
                for r in report.robustness_misses:
                    print(f"  {r['id']} {r['rewrite']}")
    return 1 if view["failures"] else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
