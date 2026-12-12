"""Curriculum content inventory: schema validation, totals, Grade 4 drafts, honesty rules."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from taleem_core.tools import curriculum_inventory as ci

REPO = ci.DEFAULT_ROOT


def _v2(grade: str = "G1", **over: Any) -> dict[str, Any]:
    spine: dict[str, Any] = {
        "schema": "taleem.curriculum-spine",
        "schema_version": 2,
        "grade": grade,
        "subjects": [
            {
                "key": "math",
                "title": "Mathematics",
                "status": "sourced",
                "source_ids": ["ncp-math-pg"],
                "source_required": None,
                "review_requirements": ["subject_expert"],
                "units": [
                    {
                        "key": f"{grade}-MATH-A",
                        "title": "Numbers and Operations",
                        "source_ref": "Domain A",
                        "objectives": ["M-01-A-01", "M-01-A-02"],
                        "lessons": [
                            {
                                "id": f"{grade}-MATH-A-L01",
                                "title": "Count objects",
                                "objectives": ["M-01-A-01"],
                                "status": "not_started",
                            },
                            {
                                "id": f"{grade}-MATH-A-L02",
                                "title": "Read and write numbers",
                                "objectives": ["M-01-A-02"],
                                "status": "in_review",
                            },
                        ],
                    }
                ],
            },
            {
                "key": "urdu",
                "title": "Urdu",
                "status": "source_required",
                "source_ids": [],
                "source_required": {"needed": "transcribe the Urdu SLOs", "reason": "scanned"},
                "review_requirements": [],
                "units": [],
            },
        ],
        "objectives": [
            {
                "id": f"M-01-A-0{i}",
                "code": f"M-01-A-0{i}",
                "subject_key": "math",
                "unit": f"{grade}-MATH-A",
                "source_id": "ncp-math-pg",
                "text_verified": False,
                "extraction_flags": [],
                "prerequisites": [],
            }
            for i in (1, 2)
        ],
    }
    spine.update(over)
    return spine


def _pack(tmp: Path, roster: dict[str, list[str]]) -> Path:
    p = tmp / "pack.json"
    p.write_text(
        json.dumps(
            {
                "grades": [
                    {"key": g, "subjects": [{"key": k} for k in ks]} for g, ks in roster.items()
                ]
            }
        )
    )
    return p


def _write(root: Path, folder: str, spine: dict[str, Any]) -> None:
    d = root / "curriculum" / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "spine.json").write_text(json.dumps(spine))


@pytest.fixture
def tmp_root(tmp_path: Path) -> Path:
    _write(tmp_path, "G1", _v2())
    return tmp_path


def test_curriculum_inventory_totals(tmp_root: Path) -> None:
    inv = ci.build(tmp_root, _pack(tmp_root, {"G1": ["math", "urdu"]}))
    t = inv.totals()
    assert t["subjects"] == 2
    assert t["subjects_sourced"] == 1
    assert t["subjects_source_required"] == 1
    assert t["objectives"] == 2
    assert t["lessons"] == 2
    assert t["lesson_status"]["not_started"] == 1
    assert t["lesson_status"]["in_review"] == 1
    assert t["lesson_status"]["approved"] == 0
    assert t["unverified_statements"] == 2
    assert inv.problems == []


def test_curriculum_inventory_reports_source_required(tmp_root: Path) -> None:
    inv = ci.build(tmp_root, _pack(tmp_root, {"G1": ["math", "urdu"]}))
    md = ci.to_markdown(inv)
    assert "## Source required" in md
    assert "transcribe the Urdu SLOs" in md
    urdu = next(s for s in ci.to_json(inv)["subjects"] if s["subject"] == "urdu")
    assert urdu["status"] == "source_required"
    assert urdu["lessons"] == 0


def test_curriculum_inventory_never_counts_approval_without_record(tmp_path: Path) -> None:
    spine = _v2()
    spine["subjects"][0]["units"][0]["lessons"][0]["status"] = "approved"
    _write(tmp_path, "G1", spine)
    inv = ci.build(tmp_path, _pack(tmp_path, {"G1": ["math", "urdu"]}))
    t = inv.totals()
    assert t["lesson_status"]["approved"] == 0
    assert t["lesson_status"][ci._BAD] == 1
    assert any("without an approval record" in p for p in inv.problems)


def test_curriculum_inventory_counts_approval_with_record(tmp_path: Path) -> None:
    spine = _v2()
    lesson = spine["subjects"][0]["units"][0]["lessons"][0]
    lesson["status"] = "approved"
    lesson["approval"] = {
        "approved_by": "reviewer-1",
        "approved_at": "2026-12-12",
        "review_record": "studio:review/123",
    }
    _write(tmp_path, "G1", spine)
    inv = ci.build(tmp_path, _pack(tmp_path, {"G1": ["math", "urdu"]}))
    assert inv.totals()["lesson_status"]["approved"] == 1


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda s: s.pop("objectives"), "missing key 'objectives'"),
        (lambda s: s["subjects"][0].update(status="done"), "unknown status 'done'"),
        (lambda s: s["subjects"][1]["source_required"].pop("needed"), "says nothing needed"),
        (lambda s: s["subjects"][0].update(source_ids=[]), "names no source"),
        (
            lambda s: s["subjects"][0]["units"][0]["lessons"][0].update(objectives=["X-1"]),
            "cites unknown objective X-1",
        ),
        (lambda s: s["objectives"][0].update(text_verified=True), "claims verified text"),
        (lambda s: s.update(grade="G13"), "unknown grade key"),
    ],
)
def test_curriculum_inventory_schema_validation(tmp_path: Path, mutate: Any, message: str) -> None:
    spine = copy.deepcopy(_v2())
    mutate(spine)
    _write(tmp_path, "G1", spine)
    with pytest.raises(ci.InventoryError) as exc:
        ci.build(tmp_path, _pack(tmp_path, {"G1": ["math", "urdu"]}))
    assert any(message in p for p in exc.value.problems)


def test_curriculum_inventory_flags_subject_outside_pack_roster(tmp_root: Path) -> None:
    inv = ci.build(tmp_root, _pack(tmp_root, {"G1": ["math", "gk"]}))
    assert any("'urdu' is not in the PK-NCP pack roster for G1" in p for p in inv.problems)
    assert inv.pack_gaps == {"G1": ["gk"]}


def test_curriculum_inventory_unresolved_prerequisite_reported(tmp_path: Path) -> None:
    spine = _v2()
    spine["objectives"][1]["prerequisites"] = ["E-00-A-99"]
    _write(tmp_path, "G1", spine)
    inv = ci.build(tmp_path, _pack(tmp_path, {"G1": ["math", "urdu"]}))
    assert any("unresolved prerequisite E-00-A-99" in p for p in inv.problems)


# --------------------------------------------------------------------- the real repository


@pytest.fixture(scope="module")
def real() -> ci.Inventory:
    return ci.build(REPO)


def test_curriculum_inventory_counts_grade4_ai_drafts(real: ci.Inventory) -> None:
    drafts = len(list((REPO / "curriculum/grade-4/ai-drafts").glob("*.json")))
    assert drafts == 139
    g4 = [s for s in real.subjects if s.spine == "curriculum/grade-4/spine.json"]
    assert sum(s.lesson_status["ai_draft"] for s in g4) == 139
    assert all(s.status == "authored" for s in g4)
    assert real.totals()["lesson_status"]["ai_draft"] == 139


def test_curriculum_inventory_real_repo_nothing_approved(real: ci.Inventory) -> None:
    t = real.totals()
    assert t["lesson_status"]["approved"] == 0
    assert t["lesson_status"][ci._BAD] == 0
    assert t["lesson_status"]["in_review"] == 0


def test_curriculum_inventory_every_grade_present(real: ci.Inventory) -> None:
    assert {s.grade for s in real.subjects} == set(ci.GRADE_ORDER)
    for g in ci.GRADE_ORDER:
        assert any(s.grade == g and s.status == "sourced" for s in real.subjects), g


def test_curriculum_inventory_real_source_required_reported(real: ci.Inventory) -> None:
    sr = {(s.grade, s.key) for s in real.subjects if s.status == "source_required"}
    assert ("G1", "urdu") in sr
    assert ("G12", "urdu") in sr
    assert ("G6", "islamiat_ethics") in sr


def test_curriculum_inventory_committed_outputs_are_current() -> None:
    assert ci.main(["--root", str(REPO), "--check"]) == 0
