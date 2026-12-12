"""Academic records, pure domain (ACADEMIC_RECORDS_CONTRACT): the calendar, standing as of a
moment, grade completion against the pack's requirements across the whole journey (KG through
G11-style keys, not only Grade 4), document bodies, and the immutable signed snapshot: hash,
signature, verification and tampering.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime

import pytest

from taleem_core.auth.signer import EnvSeedSigner
from taleem_core.contexts.records.adapters.signing import (
    DEFAULT_RECORDS_DEV_SEED,
    DEV_RECORDS_KID,
    StaticKeyRing,
    build_records_signer,
)
from taleem_core.contexts.records.domain.academic import (
    COMPLETED,
    CONTENT_UNAVAILABLE,
    IN_PROGRESS,
    NOT_ACCREDITED,
    NOT_STARTED,
    NOT_YET,
    PASSED,
    SOURCE_PACK_ROSTER,
    SOURCE_PUBLISHED_PATH,
    Calendar,
    GradeFacts,
    GradeNames,
    LessonFact,
    RecordsError,
    SittingFact,
    SubjectFact,
    TermSpec,
    UnitFact,
    grade_rank,
    grade_standing,
    lesson_state_at,
    requirements_for,
    transcript_body,
    unit_state_at,
)
from taleem_core.contexts.records.domain.document import (
    AcademicDocument,
    CardSignature,
    canonical_json,
    content_hash,
    current_documents,
    new_document_id,
    signing_payload,
)
from taleem_core.platform import ed25519


def at(year: int, month: int, day: int = 1) -> float:
    return datetime(year, month, day, 12, tzinfo=UTC).timestamp()


SIGNER = EnvSeedSigner.from_hex("test-records-1", "11" * 32)
KEYS = StaticKeyRing(SIGNER).keys()
CAL = Calendar()  # April start, two terms (the PK-NCP pack calendar)


def lesson(lid: str, code: str, **moments: float | None) -> LessonFact:
    return LessonFact(lid, {"en": lid}, (code,), **moments)


def sitting(sid: str, result: str, finished: float, score: float = 80.0) -> SittingFact:
    return SittingFact(sid, result, score, 70, finished - 600, finished)


def done_unit(key: str, when: float) -> UnitFact:
    """A unit whose one lesson was practised, mastered and whose check was passed at ``when``."""
    return UnitFact(
        key,
        {"en": key},
        (lesson(f"L-{key}", f"OBJ-{key}", started_at=when - 9e3, completed_at=when - 8e3),),
        (sitting(f"ucs_{key}", PASSED, when),),
    )


def facts(grade: str, *subjects: SubjectFact, attempts: tuple[float, ...] = ()) -> GradeFacts:
    return GradeFacts("PK-NCP", grade, subjects, attempts)


# ------------------------------------------------------------------------------ calendar


def test_academic_year_follows_the_pack_start_month() -> None:
    assert CAL.year_of(at(2026, 4, 1)) == "2026-27"
    assert CAL.year_of(at(2026, 3, 31)) == "2025-26"
    term1, term2, year = CAL.periods("2026-27")
    assert (term1.key, term2.key, year.key) == ("term-1", "term-2", "year")
    assert term1.start == year.start == int(datetime(2026, 4, 1, tzinfo=UTC).timestamp())
    assert term1.end == term2.start == int(datetime(2026, 10, 1, tzinfo=UTC).timestamp())
    assert term2.end == year.end == int(datetime(2027, 4, 1, tzinfo=UTC).timestamp())
    jan = Calendar(1, (TermSpec("t1", "1"), TermSpec("t2", "2"), TermSpec("t3", "3")))
    assert jan.year_of(at(2026, 6)) == "2026"
    assert [p.end - p.start > 0 for p in jan.periods("2026")] == [True] * 4
    assert CAL.years_between(at(2025, 5), at(2027, 5)) == ["2025-26", "2026-27", "2027-28"]


@pytest.mark.parametrize("label", ["2026", "2026-28", "26-27", "", "abcd-ef"])
def test_a_wrong_academic_year_label_is_refused(label: str) -> None:
    with pytest.raises(RecordsError) as err:
        CAL.periods(label)
    assert err.value.code == "INVALID_ACADEMIC_YEAR"


def test_an_unknown_period_is_refused() -> None:
    with pytest.raises(RecordsError) as err:
        CAL.period("2026-27", "term-9")
    assert err.value.code == "INVALID_PERIOD"


def test_grades_order_from_early_years_to_senior_secondary() -> None:
    keys = ["G11", "G2", "KG", "G10", "G1", "X"]
    assert sorted(keys, key=grade_rank) == ["KG", "G1", "G2", "G10", "G11", "X"]


# ------------------------------------------------------------------------- standing as of


def test_states_are_derived_as_of_a_moment_never_from_later_facts() -> None:
    lf = lesson("L1", "O1", started_at=10.0, completed_at=20.0, mastered_at=30.0)
    assert [lesson_state_at(lf, t) for t in (5, 15, 25, 35)] == [
        NOT_STARTED,
        IN_PROGRESS,
        "practised",
        "mastered",
    ]
    unit = UnitFact(
        "math.u1", {}, (lf,), (sitting("ucs_a", NOT_YET, 40.0), sitting("ucs_b", PASSED, 50.0))
    )
    assert unit_state_at(unit, 25) == "ready_for_check"
    assert unit_state_at(unit, 45) == "ready_for_check"  # a "not yet" does not complete a unit
    assert unit_state_at(unit, 51) == COMPLETED


@pytest.mark.parametrize(
    ("grade", "roster", "expected_label"),
    [
        ("KG", {"KG": ("ece",)}, "Kindergarten (early years) completed in Taleem"),
        ("G1", {"G1": ("urdu", "math")}, "Grade 1 completed in Taleem"),
        ("G9", {"G9": ("physics",)}, "Grade 9 completed in Taleem"),
    ],
)
def test_grade_completion_needs_every_subject_the_pack_roster_requires(
    grade: str, roster: dict[str, tuple[str, ...]], expected_label: str
) -> None:
    when = at(2026, 6)
    subjects = tuple(
        SubjectFact(key, {"en": key}, (done_unit(f"{key}.u1", when + i),))
        for i, key in enumerate(roster[grade])
    )
    f = facts(grade, *subjects)
    req = requirements_for(grade, roster, f)
    assert req.source == SOURCE_PACK_ROSTER and req.required_subjects == roster[grade]
    done = grade_standing(f, req, when + 3600)["completion"]
    assert done["status"] == COMPLETED and done["accredited"] is False
    assert done["label"]["en"] == f"{expected_label} — not an accredited certificate"
    assert done["completed_at"] == round(when + len(roster[grade]) - 1, 3)
    # One required subject with nothing published: the grade cannot be completed.
    wider = {grade: (*roster[grade], "arts")}
    blocked = grade_standing(f, requirements_for(grade, wider, f), when + 3600)["completion"]
    assert blocked["status"] == IN_PROGRESS and blocked["content_unavailable"] == ["arts"]
    assert blocked["label"] is None and blocked["subjects_completed"] == len(roster[grade])
    # Before anything happened, the grade had not started.
    before = grade_standing(f, req, at(2026, 1))["completion"]
    assert before["status"] == NOT_STARTED and before["completed_at"] is None


def test_a_grade_the_pack_roster_lacks_uses_the_published_path_and_says_so() -> None:
    """A G11-style key (senior secondary, not in the PK-NCP roster)."""
    when = at(2027, 2)
    f = facts(
        "G11",
        SubjectFact("physics", {"en": "Physics"}, (done_unit("physics.u1", when),)),
        SubjectFact("chemistry", {"en": "Chemistry"}, ()),  # nothing published: not required
    )
    req = requirements_for("G11", {"G10": ("physics",)}, f)
    assert req.source == SOURCE_PUBLISHED_PATH and req.required_subjects == ("physics",)
    done = grade_standing(f, req, when + 1)["completion"]
    assert done["status"] == COMPLETED and done["requirements_source"] == SOURCE_PUBLISHED_PATH
    assert done["label"]["en"] == "Grade 11 completed in Taleem — not an accredited certificate"
    # A grade with no published path at all is never "completed".
    empty = facts("G12")
    req12 = requirements_for("G12", {}, empty)
    assert req12.required_subjects == ()
    assert grade_standing(empty, req12, when)["completion"]["status"] == NOT_STARTED


def test_a_subject_outside_the_roster_is_listed_but_not_required() -> None:
    when = at(2026, 6)
    f = facts(
        "G4",
        SubjectFact("math", {"en": "Math"}, (done_unit("math.u1", when),)),
        SubjectFact("coding", {"en": "Coding"}, (done_unit("coding.u1", when),)),
    )
    subjects = grade_standing(f, requirements_for("G4", {"G4": ("math",)}, f), when + 1)["subjects"]
    assert [(s["subject_key"], s["required"]) for s in subjects] == [
        ("math", True),
        ("coding", False),
    ]
    missing = grade_standing(f, requirements_for("G4", {"G4": ("urdu",)}, f), when + 1)
    assert missing["subjects"][0]["status"] == CONTENT_UNAVAILABLE


# ---------------------------------------------------------------------------- documents


def _term_facts() -> GradeFacts:
    """Term 1 2026-27: unit 1 passed (June). Term 2: unit 2 passed (December)."""
    return facts(
        "G4",
        SubjectFact(
            "math",
            {"en": "Math"},
            (done_unit("math.u1", at(2026, 6)), done_unit("math.u2", at(2026, 12))),
        ),
        attempts=(at(2026, 5), at(2026, 11)),
    )


def _card(issued: float, f: GradeFacts | None = None, supersedes: str | None = None) -> dict:
    """A transcript body over the term facts (the name is kept short for the tests below)."""
    f = f or _term_facts()
    return transcript_body(
        document_id=new_document_id(),
        student_ref="stu_1",
        learner_display_name="Zara",
        grades=[(f, requirements_for("G4", {"G4": ("math",)}, f))],
        current_grade_key="G4",
        calendar=CAL,
        issued_at=issued,
        supersedes=supersedes,
        promotions={"G4": {"promoted_at": at(2027, 2), "overall_percent": 81.0}},
    )


def test_the_transcript_shows_the_standing_as_of_its_issue_never_later_facts() -> None:
    autumn = _card(at(2026, 9))
    (g4,) = autumn["grades"]
    assert g4["completion"]["status"] == IN_PROGRESS and g4["promotion"] is None
    assert g4["totals"]["units_completed"] == 1 and g4["academic_years"] == ["2026-27"]
    spring = _card(at(2027, 3))
    (g4,) = spring["grades"]
    assert g4["completion"]["status"] == COMPLETED
    assert g4["promotion"]["accredited"] is False
    assert g4["promotion"]["label"]["en"].endswith("not an accredited qualification")
    for body in (autumn, spring):
        assert body["notice"] == NOT_ACCREDITED and body["accredited"] is False
        assert body["notice"]["en"] == "Taleem internal record — not an accredited qualification"


def test_the_transcript_covers_the_whole_journey_in_order() -> None:
    when = at(2026, 6)
    kg = facts("KG", SubjectFact("ece", {}, (done_unit("ece.u1", at(2023, 6)),)))
    g4 = _term_facts()
    g5 = facts("G5", SubjectFact("math", {}, (UnitFact("math.u1", {}, (lesson("x", "y"),)),)))
    g11 = facts("G11", SubjectFact("physics", {}, (done_unit("physics.u1", when),)))
    roster = {"KG": ("ece",), "G4": ("math",), "G5": ("math",)}
    body = transcript_body(
        document_id=new_document_id(),
        student_ref="stu_1",
        learner_display_name="Zara",
        grades=[(f, requirements_for(f.grade_key, roster, f)) for f in (g11, g5, g4, kg)],
        current_grade_key="G5",
        calendar=CAL,
        issued_at=at(2027, 3),
        supersedes=None,
        report_cards=[{"grade_key": "G4", "card_id": "rpc_x", "academic_year": "2026-27"}],
    )
    grades = body["grades"]
    assert [g["grade_key"] for g in grades] == ["KG", "G4", "G5", "G11"]
    kg_entry, g4_entry, g5_entry, g11_entry = grades
    assert kg_entry["completion"]["status"] == COMPLETED
    assert kg_entry["academic_years"] == ["2023-24"]
    assert g4_entry["report_cards"][0]["card_id"] == "rpc_x"
    assert g5_entry["current"] is True and g5_entry["completion"]["status"] == NOT_STARTED
    assert g11_entry["completion"]["requirements_source"] == SOURCE_PUBLISHED_PATH
    assert body["totals"]["grades_completed"] == 3
    assert body["accredited"] is False and body["notice"] == NOT_ACCREDITED


# ------------------------------------------------------------------- signed snapshot


def _issued() -> AcademicDocument:
    return AcademicDocument.issue(_card(at(2027, 1)), SIGNER, requested_by_role="guardian")


def test_an_issued_document_is_canonical_hashed_and_signed() -> None:
    doc = _issued()
    assert doc.body_json == canonical_json(json.loads(doc.body_json))
    assert doc.content_hash == content_hash(doc.body_json)
    assert ed25519.verify(
        bytes.fromhex(doc.signature),
        signing_payload(doc.document_id, doc.content_hash),
        KEYS["test-records-1"],
    )
    assert doc.verify(KEYS) and doc.matches(doc.content_hash.upper())
    assert (doc.kind, doc.grade_key, doc.academic_year, doc.period_key) == (
        "transcript",
        "",
        "",
        "",
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        doc.body_json = "{}"  # type: ignore[misc]


def test_tampering_with_any_part_is_detected() -> None:
    doc = _issued()
    body = json.loads(doc.body_json)
    body["grades"][0]["completion"]["status"] = "completed"
    body["grades"][0]["subjects"][0]["lessons_mastered"] = 99
    forged = canonical_json(body)
    # The body changed, hash kept: the hash no longer covers it.
    assert not dataclasses.replace(doc, body_json=forged).verify(KEYS)
    # Body and hash both changed: the signature no longer covers the hash.
    rehashed = dataclasses.replace(doc, body_json=forged, content_hash=content_hash(forged))
    assert rehashed.integrity_ok() and not rehashed.verify(KEYS)
    # The signature itself, the kid, the row's own fields, non-canonical bytes.
    flipped = ("0" if doc.signature[0] != "0" else "1") + doc.signature[1:]
    assert not dataclasses.replace(doc, signature=flipped).verify(KEYS)
    assert not dataclasses.replace(doc, signature="zz").verify(KEYS)
    assert not dataclasses.replace(doc, signing_kid="someone-else").verify(KEYS)
    assert not dataclasses.replace(doc, student_ref="stu_2").verify(KEYS)
    assert not dataclasses.replace(doc, grade_key="G4").verify(KEYS)
    spaced = json.dumps(json.loads(doc.body_json), indent=1, ensure_ascii=False)
    assert not dataclasses.replace(doc, body_json=spaced, content_hash=content_hash(spaced)).verify(
        KEYS
    )
    # Another key, and a signature over the bare hash (no domain separation) never verify.
    other = StaticKeyRing(EnvSeedSigner.from_hex("test-records-1", "22" * 32)).keys()
    assert not doc.verify(other)
    bare = SIGNER.sign(doc.content_hash.encode()).hex()
    assert not dataclasses.replace(doc, signature=bare).verify(KEYS)
    assert (
        not doc.matches("0" * 64) and not doc.matches("") and not doc.matches(doc.content_hash[:10])
    )


def test_an_accredited_claim_cannot_be_issued_or_verified() -> None:
    body = _card(at(2027, 1))
    body["accredited"] = True
    assert not AcademicDocument.issue(body, SIGNER, requested_by_role="guardian").verify(KEYS)


def test_current_documents_are_the_heads_of_supersede_chains() -> None:
    first = _issued()
    second_body = _card(at(2027, 2), supersedes=first.document_id)
    second = AcademicDocument.issue(second_body, SIGNER, requested_by_role="student")
    assert current_documents([first, second]) == [second]
    assert first.verify(KEYS) and second.verify(KEYS)


# ---------------------------------------------------------------------------- signer


def test_the_development_key_is_development_only() -> None:
    dev = build_records_signer(seed_hex="", kid="anything", production=False)
    assert dev is not None and dev.kid == DEV_RECORDS_KID
    doc = AcademicDocument.issue(_card(at(2027, 1)), dev, requested_by_role="guardian")
    assert doc.development_key
    assert build_records_signer(seed_hex="", kid="k", production=True) is None
    assert build_records_signer(seed_hex=DEFAULT_RECORDS_DEV_SEED, kid="k", production=True) is None
    assert build_records_signer(seed_hex="33" * 32, kid="dev-x", production=True) is None
    real = build_records_signer(seed_hex="33" * 32, kid="taleem-records-1", production=True)
    assert real is not None and real.kid == "taleem-records-1"
    # A production key ring does not trust a development signature.
    assert not doc.verify(StaticKeyRing(real).keys())


def test_retired_keys_still_verify_after_rotation() -> None:
    doc = _issued()
    new = EnvSeedSigner.from_hex("test-records-2", "44" * 32)
    old_pub = KEYS["test-records-1"].hex()
    ring = StaticKeyRing.from_config(new, f"test-records-1:{old_pub}")
    assert doc.verify(ring.keys())
    assert {k["kid"] for k in ring.jwks()["keys"]} == {"test-records-1", "test-records-2"}


# ------------------------------------------------------------ report-card signatures


def _sig(card_hash: str = "ab" * 32) -> CardSignature:
    return CardSignature.sign(
        card_id="rpc_1",
        student_ref="stu_1",
        card_hash=card_hash,
        signer=SIGNER,
        signed_at=at(2026, 10),
        grade_key="G4",
        academic_year="2026-27",
        period_key="term-1",
        requested_by_role="guardian",
    )


def test_a_report_card_signature_binds_the_card_id_to_its_hash() -> None:
    sig = _sig()
    assert sig.verify("ab" * 32, KEYS) and sig.matches("AB" * 32)
    # The reporting card changed after signing (its hash moved): no longer valid.
    assert not sig.verify("cd" * 32, KEYS)
    assert not dataclasses.replace(sig, card_id="rpc_2").verify("ab" * 32, KEYS)
    assert not dataclasses.replace(sig, content_hash="cd" * 32).verify("cd" * 32, KEYS)
    assert not dataclasses.replace(sig, signing_kid="nope").verify("ab" * 32, KEYS)
    assert not sig.matches("cd" * 32)
    with pytest.raises(ValueError):
        _sig("short")


def test_grades_are_ordered_and_named_by_the_pack_scheme_not_a_constant() -> None:
    """Another pack's scheme (Reception, Y1 ... Y13): its order and labels, never PK-NCP's."""
    names = GradeNames(
        ("REC", "Y1", "Y12"),
        {"REC": {"en": "Reception"}, "Y12": {"en": "Year 12", "ur": "سال 12"}},
    )
    when = at(2026, 6)
    grades = [
        (f, requirements_for(f.grade_key, {}, f))
        for f in (
            facts("Y12", SubjectFact("phy", {}, (done_unit("phy.u1", when),))),
            facts("REC", SubjectFact("play", {}, (done_unit("play.u1", at(2019, 6)),))),
        )
    ]
    body = transcript_body(
        document_id=new_document_id(),
        student_ref="stu_1",
        learner_display_name="",
        grades=grades,
        current_grade_key="Y12",
        calendar=CAL,
        issued_at=when + 1,
        supersedes=None,
        names=names,
    )
    assert [g["grade_key"] for g in body["grades"]] == ["REC", "Y12"]
    rec, y12 = body["grades"]
    assert rec["grade_label"]["en"] == "Reception"
    assert y12["completion"]["label"]["en"].startswith("Year 12 completed in Taleem")
    assert y12["completion"]["label"]["en"].endswith("not an accredited certificate")
    assert names.rank("Y1") < names.rank("Y12") < names.rank("G4")
