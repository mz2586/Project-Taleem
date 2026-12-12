"""Curriculum content inventory: one truthful count of every grade, subject, unit and lesson.

Reads every ``curriculum/*/spine.json`` and writes two files:

- ``curriculum/inventory.json``: machine-readable totals per grade, subject and unit.
- ``curriculum/CONTENT_INVENTORY.md``: the same, for people, with the outstanding review work,
  which subjects are sourced and which still need a source, and every problem found.

Two spine formats are read:

- schema 2 (``taleem.curriculum-spine``): the NCP-sourced spines ``curriculum/ECE`` ... ``G12``
  built by ``curriculum/ncp/extraction/build_ncp_spines.py``. Lessons carry a ``status``.
- schema 1: the legacy Grade 4 spine (``curriculum/grade-4/spine.json``), Taleem-authored
  objectives. A lesson counts as ``ai_draft`` when ``curriculum/grade-4/ai-drafts/<code>.json``
  exists, else ``not_started``. The tool never writes to that folder.

Honesty rules, enforced in code:

- A lesson counts as ``approved`` only if it carries an ``approval`` record naming who approved
  it, when, and the review record. A lesson marked approved without one is reported as a problem
  and counted under ``approved_without_record``, never as approved.
- A subject with ``status: source_required`` is reported as such, with what is needed.
- Every spine subject is checked against the PK-NCP pack roster for its grade; a subject the
  pack does not list for that grade is flagged, and pack subjects with no spine are listed.

Usage (from ``services/core-api``)::

    python -m taleem_core.tools.curriculum_inventory          # regenerate the two files
    python -m taleem_core.tools.curriculum_inventory --check  # exit 1 if they are stale
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .curriculum_review_tracker import EXTRA_LANES, STUDIO_ROLES

DEFAULT_ROOT = Path(__file__).resolve().parents[5]
PACK_PATH = Path(__file__).resolve().parents[1] / "contexts/curriculum_studio/packs/pk-ncp.json"
INVENTORY_JSON = "curriculum/inventory.json"
INVENTORY_MD = "curriculum/CONTENT_INVENTORY.md"
SOURCES_JSON = "curriculum/ncp/sources.json"

LESSON_STATUSES: tuple[str, ...] = ("not_started", "ai_draft", "in_review", "approved")
SUBJECT_STATUSES: tuple[str, ...] = ("sourced", "source_required", "authored")
APPROVAL_FIELDS: tuple[str, ...] = ("approved_by", "approved_at", "review_record")
GRADE_ORDER: tuple[str, ...] = ("ECE", "KG", *(f"G{i}" for i in range(1, 13)))
SPINE_SCHEMA = "taleem.curriculum-spine"
LEGACY_SUBJECT_KEYS = {"islamiat_ethics": "islamiat_ethics", "science": "science"}


class InventoryError(ValueError):
    """A spine is structurally invalid (fails closed: no inventory is written)."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


# --------------------------------------------------------------------------------- data model


@dataclass
class UnitRow:
    key: str
    title: str
    source_ref: str
    objectives: int
    lessons: int
    status: Counter[str]
    extra_reviews: list[str]


@dataclass
class SubjectRow:
    grade: str
    key: str
    title: str
    status: str  # sourced | source_required | authored
    sources: list[str]
    objectives: int
    lessons: int
    lesson_status: Counter[str]
    units: list[UnitRow]
    review_requirements: list[str]
    source_required: dict[str, Any] | None
    unverified_statements: int
    flagged_statements: int
    spine: str
    in_pack_roster: bool


@dataclass
class Inventory:
    subjects: list[SubjectRow] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    pack_gaps: dict[str, list[str]] = field(default_factory=dict)
    sources: list[dict[str, Any]] = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)

    def totals(self) -> dict[str, Any]:
        status: Counter[str] = Counter()
        for s in self.subjects:
            status.update(s.lesson_status)
        return {
            "grades": len({s.grade for s in self.subjects}),
            "subjects": len(self.subjects),
            "subjects_sourced": sum(s.status == "sourced" for s in self.subjects),
            "subjects_source_required": sum(s.status == "source_required" for s in self.subjects),
            "subjects_authored": sum(s.status == "authored" for s in self.subjects),
            "units": sum(len(s.units) for s in self.subjects),
            "objectives": sum(s.objectives for s in self.subjects),
            "lessons": sum(s.lessons for s in self.subjects),
            "lesson_status": {k: status.get(k, 0) for k in (*LESSON_STATUSES, _BAD)},
            "unverified_statements": sum(s.unverified_statements for s in self.subjects),
        }


_BAD = "approved_without_record"


# --------------------------------------------------------------------------------- helpers


def has_approval_record(lesson: dict[str, Any]) -> bool:
    rec = lesson.get("approval")
    return isinstance(rec, dict) and all(
        isinstance(rec.get(f), str) and rec[f].strip() for f in APPROVAL_FIELDS
    )


def effective_status(lesson: dict[str, Any], where: str, problems: list[str]) -> str:
    status = lesson.get("status")
    if status not in LESSON_STATUSES:
        problems.append(f"{where}: lesson {lesson.get('id')} has unknown status {status!r}")
        return "not_started"
    if status == "approved" and not has_approval_record(lesson):
        problems.append(
            f"{where}: lesson {lesson.get('id')} is marked approved without an approval record "
            f"({', '.join(APPROVAL_FIELDS)}); not counted as approved"
        )
        return _BAD
    return str(status)


def load_pack_roster(path: Path = PACK_PATH) -> dict[str, set[str]]:
    pack = json.loads(path.read_text(encoding="utf-8"))
    return {g["key"]: {s["key"] for s in g["subjects"]} for g in pack["grades"]}


# --------------------------------------------------------------------------------- validation


def validate_v2(spine: dict[str, Any], where: str) -> list[str]:
    """Structural problems that make a schema-2 spine unusable (fail closed)."""
    errs: list[str] = []
    for k in ("schema", "schema_version", "grade", "subjects", "objectives"):
        if k not in spine:
            errs.append(f"{where}: missing key {k!r}")
    if errs:
        return errs
    if spine["schema"] != SPINE_SCHEMA or spine["schema_version"] != 2:
        errs.append(f"{where}: unsupported schema {spine['schema']!r} v{spine['schema_version']}")
    ids = [o.get("id") for o in spine["objectives"]]
    if len(ids) != len(set(ids)):
        dup = sorted(k for k, v in Counter(ids).items() if v > 1)
        errs.append(f"{where}: duplicate objective ids {dup[:5]}")
    known = set(ids)
    for o in spine["objectives"]:
        for k in ("id", "code", "subject_key", "unit", "source_id", "text_verified"):
            if k not in o:
                errs.append(f"{where}: objective {o.get('id')} missing {k!r}")
        if o.get("text_verified") is not False and not o.get("verification"):
            errs.append(f"{where}: objective {o.get('id')} claims verified text without a record")
    for s in spine["subjects"]:
        st = s.get("status")
        if st not in SUBJECT_STATUSES:
            errs.append(f"{where}: subject {s.get('key')} has unknown status {st!r}")
        if st == "source_required":
            sr = s.get("source_required") or {}
            if not sr.get("needed"):
                errs.append(f"{where}: source_required subject {s.get('key')} says nothing needed")
            if s.get("units"):
                errs.append(f"{where}: source_required subject {s.get('key')} has units")
        if st == "sourced" and not s.get("source_ids"):
            errs.append(f"{where}: sourced subject {s.get('key')} names no source")
        for u in s.get("units", []):
            for oid in u.get("objectives", []):
                if oid not in known:
                    errs.append(f"{where}: unit {u.get('key')} lists unknown objective {oid}")
            for ls in u.get("lessons", []):
                if not ls.get("title"):
                    errs.append(f"{where}: lesson {ls.get('id')} has no title")
                for oid in ls.get("objectives", []):
                    if oid not in known:
                        errs.append(f"{where}: lesson {ls.get('id')} cites unknown objective {oid}")
    return errs


# --------------------------------------------------------------------------------- readers


def read_v2(
    spine: dict[str, Any], rel: str, roster: dict[str, set[str]], inv: Inventory
) -> set[str]:
    grade = str(spine["grade"])
    objs = {o["id"]: o for o in spine["objectives"]}
    covered: set[str] = set()
    for s in spine["subjects"]:
        units: list[UnitRow] = []
        lesson_status: Counter[str] = Counter()
        n_obj = 0
        unverified = flagged = 0
        for u in s.get("units", []):
            st: Counter[str] = Counter(
                effective_status(ls, f"{rel} {u['key']}", inv.problems) for ls in u["lessons"]
            )
            lesson_status.update(st)
            n_obj += len(u["objectives"])
            for oid in u["objectives"]:
                o = objs[oid]
                unverified += o.get("text_verified") is False
                flagged += bool(o.get("extraction_flags"))
            units.append(
                UnitRow(
                    key=u["key"],
                    title=u.get("title", ""),
                    source_ref=u.get("source_ref", ""),
                    objectives=len(u["objectives"]),
                    lessons=len(u["lessons"]),
                    status=st,
                    extra_reviews=list(u.get("review_requirements", [])),
                )
            )
        pack_keys = [s["key"], *s.get("pack_subjects", [])]
        in_roster = any(k in roster.get(grade, set()) for k in pack_keys)
        if not in_roster:
            inv.problems.append(
                f"{rel}: subject {s['key']!r} is not in the PK-NCP pack roster for {grade}"
            )
        covered.update(pack_keys)
        inv.subjects.append(
            SubjectRow(
                grade=grade,
                key=s["key"],
                title=s.get("title", s["key"]),
                status=s["status"],
                sources=list(s.get("source_ids", [])),
                objectives=n_obj,
                lessons=sum(u.lessons for u in units),
                lesson_status=lesson_status,
                units=units,
                review_requirements=list(s.get("review_requirements", [])),
                source_required=s.get("source_required"),
                unverified_statements=unverified,
                flagged_statements=flagged,
                spine=rel,
                in_pack_roster=in_roster,
            )
        )
    return covered


def read_v1(
    spine: dict[str, Any], rel: str, root: Path, roster: dict[str, set[str]], inv: Inventory
) -> set[str]:
    """The legacy Grade 4 spine: authored objectives, one planned lesson each."""
    grade = str(spine["grade"])
    drafts_dir = root / Path(rel).parent / "ai-drafts"
    drafts = {p.stem for p in drafts_dir.glob("*.json")} if drafts_dir.is_dir() else set()
    objectives = {o["code"]: o for o in spine["objectives"]}
    covered: set[str] = set()
    for subj in spine["hierarchy"]["subjects"]:
        units: list[UnitRow] = []
        lesson_status: Counter[str] = Counter()
        for ch in subj["chapters"]:
            st: Counter[str] = Counter(
                "ai_draft" if code in drafts else "not_started" for code in ch["objectives"]
            )
            lesson_status.update(st)
            units.append(
                UnitRow(
                    key=ch["key"],
                    title=ch["title"],
                    source_ref="Taleem-authored",
                    objectives=len(ch["objectives"]),
                    lessons=len(ch["objectives"]),
                    status=st,
                    extra_reviews=[],
                )
            )
        key = LEGACY_SUBJECT_KEYS.get(subj["key"], subj["key"])
        tracks = {t["prefix"] for t in subj.get("tracks", [])}
        reviews = [*STUDIO_ROLES]
        if "ISL" in tracks:
            reviews.append(f"scholar ({EXTRA_LANES['scholar']} stage note)")
        if "ETH" in tracks:
            reviews.append(f"safeguarding ({EXTRA_LANES['safeguarding']} stage note)")
        in_roster = key in roster.get(grade, set())
        if not in_roster:
            inv.problems.append(
                f"{rel}: subject {key!r} is not in the PK-NCP pack roster for {grade}"
            )
        covered.add(key)
        n = sum(u.objectives for u in units)
        for ch in subj["chapters"]:
            for code in ch["objectives"]:
                if code not in objectives:
                    inv.problems.append(
                        f"{rel}: chapter {ch['key']} lists unknown objective {code}"
                    )
        inv.subjects.append(
            SubjectRow(
                grade=grade,
                key=key,
                title=(
                    subj.get("tracks", [{}])[0].get("title", key)
                    if len(tracks) == 1
                    else " / ".join(t["title"] for t in subj["tracks"])
                ),
                status="authored",
                sources=sorted({s["path"] for s in spine.get("sources", [])}),
                objectives=n,
                lessons=n,
                lesson_status=lesson_status,
                units=units,
                review_requirements=reviews,
                source_required=None,
                unverified_statements=0,
                flagged_statements=0,
                spine=rel,
                in_pack_roster=in_roster,
            )
        )
    return covered


def build(root: Path = DEFAULT_ROOT, pack_path: Path = PACK_PATH) -> Inventory:
    inv = Inventory()
    roster = load_pack_roster(pack_path)
    structural: list[str] = []
    covered: dict[str, set[str]] = {}
    all_ids: set[str] = set()
    prereqs: list[tuple[str, str, str]] = []
    for path in sorted((root / "curriculum").glob("*/spine.json")):
        rel = path.relative_to(root).as_posix()
        spine = json.loads(path.read_text(encoding="utf-8"))
        grade = str(spine.get("grade", path.parent.name))
        if grade not in GRADE_ORDER:
            structural.append(f"{rel}: unknown grade key {grade!r}")
            continue
        if spine.get("schema_version") == 1:
            covered.setdefault(grade, set()).update(read_v1(spine, rel, root, roster, inv))
            all_ids.update(o["code"] for o in spine["objectives"])
            continue
        errs = validate_v2(spine, rel)
        if errs:
            structural += errs
            continue
        covered.setdefault(grade, set()).update(read_v2(spine, rel, roster, inv))
        for o in spine["objectives"]:
            all_ids.add(o["id"])
            prereqs += [(rel, o["id"], p) for p in o.get("prerequisites", [])]
    if structural:
        raise InventoryError(structural)
    for rel, oid, p in prereqs:
        if p not in all_ids:
            inv.problems.append(f"{rel}: objective {oid} has unresolved prerequisite {p}")
    for g, keys in roster.items():
        missing = sorted(keys - covered.get(g, set()))
        if missing:
            inv.pack_gaps[g] = missing
    order = {g: i for i, g in enumerate(GRADE_ORDER)}
    inv.subjects.sort(key=lambda s: (order[s.grade], s.spine, s.key))
    src = root / SOURCES_JSON
    if src.exists():
        reg = json.loads(src.read_text(encoding="utf-8"))
        inv.sources = list(reg.get("sources", []))
        inv.anomalies = list(reg.get("extraction_anomalies", []))
    return inv


# --------------------------------------------------------------------------------- rendering


def to_json(inv: Inventory) -> dict[str, Any]:
    return {
        "schema": "taleem.curriculum-inventory",
        "generated_by": "taleem_core.tools.curriculum_inventory",
        "notice": "No lesson is approved. Objective statements in the NCP spines are unverified "
        "machine extractions; see each spine's notice.",
        "totals": inv.totals(),
        "subjects": [
            {
                "grade": s.grade,
                "subject": s.key,
                "title": s.title,
                "status": s.status,
                "spine": s.spine,
                "sources": s.sources,
                "in_pack_roster": s.in_pack_roster,
                "objectives": s.objectives,
                "lessons": s.lessons,
                "lesson_status": {k: s.lesson_status.get(k, 0) for k in (*LESSON_STATUSES, _BAD)},
                "unverified_statements": s.unverified_statements,
                "flagged_statements": s.flagged_statements,
                "review_requirements": s.review_requirements,
                "source_required": s.source_required,
                "units": [
                    {
                        "key": u.key,
                        "title": u.title,
                        "source_ref": u.source_ref,
                        "objectives": u.objectives,
                        "lessons": u.lessons,
                        "lesson_status": dict(sorted(u.status.items())),
                        "extra_reviews": u.extra_reviews,
                    }
                    for u in s.units
                ],
            }
            for s in inv.subjects
        ],
        "pack_subjects_without_spine": inv.pack_gaps,
        "problems": inv.problems,
        "extraction_anomalies": inv.anomalies,
    }


def _cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip() or "-"


def _status_text(c: Counter[str]) -> str:
    parts = [f"{k} {c[k]}" for k in (*LESSON_STATUSES, _BAD) if c.get(k)]
    return ", ".join(parts) or "-"


def to_markdown(inv: Inventory) -> str:
    t = inv.totals()
    ls = t["lesson_status"]
    out: list[str] = [
        "# Curriculum content inventory",
        "",
        "GENERATED by `python -m taleem_core.tools.curriculum_inventory` from "
        "`curriculum/*/spine.json`. Do not edit by hand.",
        "",
        "**No lesson is approved.** NCP objective statements are machine-extracted short "
        "quotations of the official documents and have not been checked against the source "
        "pages by a person. Lesson plans are titles only. The Grade 4 AI drafts are unreviewed.",
        "",
        "## Totals",
        "",
        "| Measure | Count |",
        "| --- | --- |",
        f"| Grades | {t['grades']} |",
        f"| Grade x subject entries | {t['subjects']} |",
        f"| Sourced (NCP) | {t['subjects_sourced']} |",
        f"| Source required | {t['subjects_source_required']} |",
        f"| Taleem-authored (Grade 4 legacy spine) | {t['subjects_authored']} |",
        f"| Units | {t['units']} |",
        f"| Objectives | {t['objectives']} |",
        f"| Planned lessons | {t['lessons']} |",
        f"| Lessons not started | {ls['not_started']} |",
        f"| Lessons with an AI draft | {ls['ai_draft']} |",
        f"| Lessons in review | {ls['in_review']} |",
        f"| Lessons approved (with approval record) | {ls['approved']} |",
        f"| Marked approved without a record (not counted) | {ls[_BAD]} |",
        f"| Objective statements not yet verified | {t['unverified_statements']} |",
        "",
        "## Grade x subject",
        "",
        "| Grade | Subject | Status | Units | Objectives | Lessons | Lesson status | "
        "Unverified / flagged statements | In pack roster |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in inv.subjects:
        out.append(
            f"| {s.grade} | {_cell(s.title)} (`{s.key}`) | {s.status} | {len(s.units)} | "
            f"{s.objectives} | {s.lessons} | {_status_text(s.lesson_status)} | "
            f"{s.unverified_statements} / {s.flagged_statements} | "
            f"{'yes' if s.in_pack_roster else 'NO'} |"
        )
    out += ["", "## Source required", ""]
    sr = [s for s in inv.subjects if s.status == "source_required"]
    if not sr:
        out.append("None.")
    groups: dict[str, list[str]] = {}
    for s in sr:
        groups.setdefault(s.key, []).append(s.grade)
    for key, grades in groups.items():
        s = next(x for x in sr if x.key == key)
        req = s.source_required or {}
        out += [
            f"### {_cell(s.title)} (`{key}`): {', '.join(grades)}",
            "",
            f"- Why: {req.get('reason', '-')}",
            f"- Needed: {req.get('needed', '-')}",
            f"- Located documents: {', '.join(req.get('located_documents', [])) or '-'}",
        ]
        if req.get("also_required"):
            out.append(f"- Also: {req['also_required']}")
        out.append("")
    out += ["## Outstanding review requirements", ""]
    reviews: dict[str, list[str]] = {}
    for s in inv.subjects:
        if s.status != "source_required":
            reviews.setdefault("; ".join(s.review_requirements), []).append(f"{s.grade} {s.key}")
    for req_text, who in reviews.items():
        out.append(f"- {req_text}: {len(who)} grade x subject entries")
    extra = [(s, u) for s in inv.subjects for u in s.units if u.extra_reviews]
    for s, u in extra:
        out.append(
            f"- {s.grade} `{u.key}` ({_cell(u.title)}) also needs: {', '.join(u.extra_reviews)}"
        )
    out += ["", "## Units", ""]
    for s in inv.subjects:
        if not s.units:
            continue
        out += [
            f"### {s.grade} {_cell(s.title)} ({s.status}, `{s.spine}`)",
            "",
            "| Unit | Source reference | Title | Objectives | Lessons | Status |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for u in s.units:
            out.append(
                f"| `{u.key}` | {_cell(u.source_ref)} | {_cell(u.title)} | {u.objectives} | "
                f"{u.lessons} | {_status_text(u.status)} |"
            )
        out.append("")
    out += ["## PK-NCP pack subjects with no spine", ""]
    if not inv.pack_gaps:
        out.append("None.")
    for g in GRADE_ORDER:
        if g in inv.pack_gaps:
            out.append(f"- {g}: {', '.join(f'`{k}`' for k in inv.pack_gaps[g])}")
    out += ["", "## Problems", ""]
    out += [f"- {_cell(p)}" for p in inv.problems] or ["None."]
    out += ["", "## Extraction anomalies", ""]
    out += [f"- {_cell(a)}" for a in inv.anomalies] or ["None."]
    out += ["", "## Sources", "", "| Id | Title | Accessed |", "| --- | --- | --- |"]
    for src in inv.sources:
        out.append(f"| `{src['id']}` | [{_cell(src['title'])}]({src['url']}) | {src['accessed']} |")
    return "\n".join(out).rstrip() + "\n"


def render(inv: Inventory) -> dict[str, str]:
    return {
        INVENTORY_JSON: json.dumps(to_json(inv), ensure_ascii=False, indent=1) + "\n",
        INVENTORY_MD: to_markdown(inv),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--check", action="store_true", help="exit 1 if the outputs are stale")
    args = ap.parse_args(argv)
    try:
        files = render(build(args.root))
    except InventoryError as exc:
        print("invalid spine(s):", *exc.problems, sep="\n  ", file=sys.stderr)
        return 2
    stale = [
        rel
        for rel, text in files.items()
        if not (args.root / rel).exists() or (args.root / rel).read_text(encoding="utf-8") != text
    ]
    if args.check:
        if stale:
            print("stale:", ", ".join(stale), file=sys.stderr)
            return 1
        return 0
    for rel, text in files.items():
        (args.root / rel).write_text(text, encoding="utf-8")
    print("wrote", ", ".join(files))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
