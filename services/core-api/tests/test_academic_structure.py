"""Academic structure of curriculum packs: stages, grades, equivalence (ACADEMIC_STRUCTURE.md).

Covers the schema-2 model and its validation, the shipped PK-NCP (ECE to Grade 12) and GB-ENG-NC
(Reception to Year 13) structures, grade equivalence computed from each pack's own index (never a
hand-written pair table), the pack-derived progression grade helpers, and the read-only API.
"""

from __future__ import annotations

import copy
import json
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.curriculum_studio.domain.academic import STAGE_KINDS
from taleem_core.contexts.curriculum_studio.domain.equivalence import (
    equivalence_table,
    equivalent_grade,
)
from taleem_core.contexts.curriculum_studio.domain.packs import (
    CurriculumPack,
    PackError,
    default_pack,
    default_registry,
    parse_pack,
    shipped_packs_dir,
)
from taleem_core.contexts.learning.domain.progression import (
    grade_key_for,
    grade_label,
    grade_level_of,
)
from taleem_core.main import create_app
from taleem_core.platform.config import Settings


def _gb() -> CurriculumPack:
    return default_registry().require("GB-ENG-NC")


def _raw(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((shipped_packs_dir() / name).read_text(encoding="utf-8"))
    return data


# =============================================================================================
# PK-NCP: ECE to Grade 12
# =============================================================================================


def test_pk_ncp_covers_early_childhood_to_higher_secondary() -> None:
    pack = default_pack()
    s = pack.structure
    assert [g.key for g in s.grades] == ["ECE", "KG", *(f"G{n}" for n in range(1, 13))]
    assert [g.level for g in s.grades] == list(range(-1, 13))  # enrolment gradeLevel 0 = KG
    assert [(st.key, st.kind) for st in s.stages] == [
        ("ece", "early_childhood"),
        ("primary", "primary"),
        ("middle", "middle"),
        ("secondary", "secondary"),
        ("senior_secondary", "senior_secondary"),
    ]
    by_stage = {st.key: [g.key for g in s.grades_in_stage(st.key)] for st in s.stages}
    assert by_stage["ece"] == ["ECE", "KG"]
    assert by_stage["primary"] == ["G1", "G2", "G3", "G4", "G5"]
    assert by_stage["middle"] == ["G6", "G7", "G8"]
    assert by_stage["secondary"] == ["G9", "G10"]
    assert by_stage["senior_secondary"] == ["G11", "G12"]
    # ISCED levels and ages from the UIS mapping (primary from age 5).
    isced = {g.key: g.equivalence.isced_level for g in s.grades if g.equivalence}
    assert [isced[k] for k in ("ECE", "KG", "G1", "G5", "G6", "G8", "G9", "G12")] == [
        0,
        0,
        1,
        1,
        2,
        2,
        3,
        3,
    ]
    g1 = s.grade("G1")
    assert g1 is not None and g1.typical_age is not None
    assert (g1.typical_age.min, g1.typical_age.max) == (5, 6)
    assert pack.grade_label("G4") == {"ur": "جماعت 4", "en": "Grade 4"}
    assert pack.grade_label("KG") == {"ur": "KG", "en": "KG"}


def test_pk_ncp_rosters_are_sourced_and_cited() -> None:
    pack = default_pack()
    prov = pack.structure.provenance
    assert prov.validation_status == "unvalidated"
    sos = prov.source("ncc-sos-2024-r1")
    assert sos is not None and sos.url.startswith("https://ncc.gov.pk/")
    for g in pack.structure.grades:
        assert g.roster_status == "sourced", g.key
        assert "ncc-sos-2024-r1" in g.sources, g.key
    # Grade-specific facts from the Scheme of Studies.
    assert "islamiat_ethics" in pack.subjects_for("G9")
    assert "islamiat_ethics" not in pack.subjects_for("G10")
    assert "pak_studies" in pack.subjects_for("G10")
    assert "pak_studies" not in pack.subjects_for("G9")
    g11 = pack.grade_spec("G11")
    assert g11 is not None
    assert [st.key for st in g11.streams] == [
        "pre_medical",
        "pre_engineering",
        "general_science_cs",
        "humanities",
    ]
    biology = next(e for e in g11.subjects if e.key == "biology")
    assert biology.streams == ("pre_medical",)
    # The Grade 4 roster every existing Grade 4 lesson uses is intact.
    for key in ("urdu", "english", "math", "science", "social_studies", "islamiat_ethics"):
        assert pack.is_valid_grade_subject("G4", key)


def test_pk_ncp_calendar_and_assessment_descriptors() -> None:
    pack = default_pack()
    cal = pack.academic_calendar
    assert cal.year_start_month == 4 and [t.key for t in cal.terms] == ["term-1", "term-2"]
    assert [(v.stages, v.year_start_month) for v in cal.variants] == [(("senior_secondary",), 8)]
    assert cal.sources == ("ncc-sos-2024-r1",)
    kinds = {c.key: (c.kind, c.grades) for c in pack.structure.assessment_conventions}
    assert kinds["ece-formative"] == ("formative", ("ECE", "KG"))
    assert kinds["ssc"] == ("external_examination", ("G9", "G10"))
    assert kinds["hssc"] == ("external_examination", ("G11", "G12"))


# =============================================================================================
# GB-ENG-NC: Reception to Year 13 (configuration only)
# =============================================================================================


def test_england_pack_structure() -> None:
    gb = _gb()
    assert gb.country == "GB" and gb.validation_status == "unvalidated"
    assert gb.language_of_instruction == "en" and gb.direction_for("en") == "ltr"
    assert gb.default_numeral_system == "western"
    assert gb.academic_calendar.year_start_month == 9
    assert [t.key for t in gb.academic_calendar.terms] == ["autumn", "spring", "summer"]
    s = gb.structure
    assert [g.key for g in s.grades] == ["R", *(f"Y{n}" for n in range(1, 14))]
    assert [st.key for st in s.stages] == ["eyfs", "ks1", "ks2", "ks3", "ks4", "post16"]
    assert gb.grade_key_for_level(0) == "R" and gb.grade_key_for_level(13) == "Y13"
    assert gb.grade_label("Y4") == {"en": "Year 4"}
    # Key stage 5 is qualification-led: no national roster, by design.
    for key in ("Y12", "Y13"):
        g = s.grade(key)
        assert g is not None and g.roster_status == "qualification_led" and not g.subjects
    # Languages are compulsory at key stages 2 and 3 only.
    assert "languages" not in gb.subjects_for("Y2")
    assert "languages" in gb.subjects_for("Y3") and "languages" in gb.subjects_for("Y9")
    assert set(gb.subjects_for("Y10")) == {
        "english",
        "math",
        "science",
        "computing",
        "pe",
        "citizenship",
        "religious_education",
        "relationships_sex_health_education",
    }
    assert len(gb.subjects_for("R")) == 7  # the seven EYFS areas of learning
    for src in s.provenance.sources:
        if src.publisher in ("Department for Education", "GOV.UK", "legislation.gov.uk"):
            assert src.licence.startswith("Open Government Licence v3.0"), src.id


# =============================================================================================
# Equivalence: computed, never hand-mapped
# =============================================================================================


@pytest.mark.parametrize(
    ("pk", "gb", "same_isced"),
    [
        ("ECE", None, False),  # England has no grade a year before Reception in this pack
        ("KG", "R", True),
        ("G1", "Y1", True),
        ("G4", "Y4", True),
        ("G6", "Y6", False),  # Pakistan Grade 6 is lower secondary, England Year 6 is primary
        ("G9", "Y9", False),  # Pakistan SSC is ISCED 3, England key stage 3 is ISCED 2
        ("G10", "Y10", True),
        ("G12", "Y12", True),
    ],
)
def test_pk_to_england_equivalence(pk: str, gb: str | None, same_isced: bool) -> None:
    eq = equivalent_grade(default_pack(), pk, _gb())
    assert eq.to_grade == gb
    assert eq.same_isced_level is same_isced
    if gb is not None:
        assert eq.ages_overlap
        back = equivalent_grade(_gb(), gb, default_pack())
        assert back.to_grade == pk  # symmetric


def test_england_year_13_has_no_pakistani_equivalent() -> None:
    eq = equivalent_grade(_gb(), "Y13", default_pack())
    assert eq.to_grade is None and eq.to_isced_level is None and not eq.ages_overlap
    view = eq.view()
    assert view["basis"] == "school_year" and "Not a statement" in view["disclaimer"]


def test_equivalence_table_covers_every_grade_in_order() -> None:
    table = equivalence_table(default_pack(), _gb())
    assert [r.from_grade for r in table] == list(default_pack().grade_keys)
    assert [r.to_grade for r in table] == ["R" if k == "KG" else None for k in ("ECE", "KG")] + [
        f"Y{n}" for n in range(1, 13)
    ]
    assert equivalent_grade(default_pack(), "G4", default_pack()).to_grade == "G4"


def test_equivalence_refuses_unknown_grades_and_schema_1_packs() -> None:
    with pytest.raises(PackError, match="not a grade of curriculum pack PK-NCP"):
        equivalent_grade(default_pack(), "G13", _gb())
    v1 = parse_pack(
        {
            "schema_version": 1,
            "pack_id": "TEST-V1",
            "version": "0",
            "country": "ZZ",
            "education_system": "Synthetic",
            "grades": ["Y1"],
            "subject_roster": {"Y1": ["math"]},
            "academic_calendar": {"year_start_month": 9, "terms": [{"key": "t", "name": "T"}]},
            "language_of_instruction": "en",
            "default_numeral_system": "western",
            "locales": {"en": {"name": "English", "direction": "ltr"}},
            "instructional_locales": {
                "en": {
                    "required_locales": ["en"],
                    "audio_required_locales": [],
                    "readability_locales": ["en"],
                }
            },
            "readability": {"en": {"max_words_per_sentence": {"Y1": 8}, "default_max_words": 8}},
        }
    )
    with pytest.raises(PackError, match="no equivalence index"):
        equivalent_grade(v1, "Y1", _gb())
    with pytest.raises(PackError, match="no equivalence index"):
        equivalent_grade(_gb(), "Y1", v1)


# =============================================================================================
# Progression grade helpers are pack-derived
# =============================================================================================


def test_progression_helpers_read_the_pack() -> None:
    pk, gb = default_pack(), _gb()
    assert grade_key_for(0, pk) == "KG" and grade_key_for(4, pk) == "G4"
    assert grade_key_for(4, gb) == "Y4" and grade_key_for(0, gb) == "R"
    assert grade_key_for(14, gb) is None
    assert grade_level_of("G12", pk) == 12 and grade_level_of("Y13", gb) == 13
    assert grade_level_of("Y4", pk) is None
    assert grade_label("G4", pk) == {"ur": "جماعت 4", "en": "Grade 4"}
    assert grade_label("Y7", gb) == {"en": "Year 7"}
    assert grade_label("ZZ", gb) == {"en": "ZZ"}


# =============================================================================================
# Schema-2 validation
# =============================================================================================


def _grade(data: dict[str, Any], key: str) -> dict[str, Any]:
    found: dict[str, Any] = next(g for g in data["grades"] if g["key"] == key)
    return found


def _set(fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    data = copy.deepcopy(_raw("pk-ncp.json"))
    fn(data)
    return data


_CASES: list[tuple[Callable[[dict[str, Any]], Any], str]] = [
    (lambda d: d["stages"].reverse(), "stage kinds must follow the journey order"),
    (lambda d: d["stages"][0].update(kind="nursery"), "kind must be one of"),
    (lambda d: d["stages"].append(copy.deepcopy(d["stages"][0])), "duplicate keys"),
    (lambda d: _grade(d, "G4").update(stage="nope"), "is not a declared stage"),
    (lambda d: _grade(d, "G4")["equivalence"].update(school_year=5), "by exactly one year"),
    (lambda d: _grade(d, "G10")["equivalence"].update(isced_level=2), "must not decrease"),
    (lambda d: _grade(d, "G4")["equivalence"].update(isced_level=0), "school_year <= 0"),
    (lambda d: _grade(d, "G4")["equivalence"].update(isced_level=5), "must be 0-3"),
    (lambda d: _grade(d, "G4").update(level=40), "levels must be unique and increase"),
    (lambda d: _grade(d, "G4").update(typical_age={"min": 9, "max": 9}), "typical_age"),
    (lambda d: _grade(d, "G4").update(roster_status="guessed"), "roster_status must be one of"),
    (lambda d: _grade(d, "G4").update(sources=[]), "must cite at least one source"),
    (lambda d: _grade(d, "G4").update(sources=["nope"]), "unknown source 'nope'"),
    (
        lambda d: _grade(d, "G4").update(roster_status="source_required"),
        "source_required means no subject is listed",
    ),
    (
        lambda d: _grade(d, "G4").update(roster_status="qualification_led"),
        "qualification-led grade lists no subjects",
    ),
    (lambda d: _grade(d, "G4")["subjects"].append("astrology"), "not in the subjects catalogue"),
    (lambda d: _grade(d, "G4")["subjects"].append("urdu"), "duplicate subjects"),
    (
        lambda d: _grade(d, "G4")["subjects"].append({"key": "gk", "requirement": "maybe"}),
        "requirement must be one of",
    ),
    (
        lambda d: _grade(d, "G4")["subjects"].append({"key": "gk", "requirement": "conditional"}),
        "needs a note",
    ),
    (
        lambda d: _grade(d, "G9")["subjects"].append({"key": "gk", "streams": ["arts"]}),
        "unknown stream 'arts'",
    ),
    (lambda d: _grade(d, "G4").update(label={"en": "Grade 4"}), "no text for locale(s) ['ur']"),
    (lambda d: _grade(d, "G4").update(label={"en": "x", "ur": "y", "fr": "z"}), "'fr' not"),
    (lambda d: _grade(d, "G4").update(colour="blue"), "unknown field(s) ['colour']"),
    (lambda d: d["subjects"].update(astrology={"label": {"en": "A", "ur": "A"}}), "no grade's"),
    (lambda d: d["provenance"].update(validation_status="approved"), "validation_status"),
    (lambda d: d["provenance"]["sources"][0].update(url="http://x"), "https:// URL"),
    (
        lambda d: d["provenance"]["sources"].append(copy.deepcopy(d["provenance"]["sources"][0])),
        "duplicate ids",
    ),
    (lambda d: d["assessment_conventions"][0].update(grades=["G99"]), "unknown grade 'G99'"),
    (lambda d: d["assessment_conventions"][0].update(sources=[]), "must cite a source"),
    (lambda d: d["assessment_conventions"][0].update(kind="vibes"), "kind must be one of"),
    (
        lambda d: d["academic_calendar"]["variants"][0].update(stages=["nope"]),
        "unknown stage 'nope'",
    ),
    (
        lambda d: d["academic_calendar"]["instructional_days"][0].update(min=300),
        "min <= max",
    ),
    (lambda d: d["academic_calendar"].update(sources=["nope"]), "unknown source 'nope'"),
    (lambda d: d["academic_calendar"].update(holidays=[]), "unknown field(s) ['holidays']"),
]


@pytest.mark.parametrize(("mutate", "error"), _CASES)
def test_malformed_academic_structure_is_rejected(
    mutate: Callable[[dict[str, Any]], Any], error: str
) -> None:
    with pytest.raises(PackError) as exc:
        parse_pack(_set(mutate), "pk-ncp.json")
    assert error in str(exc.value)


def test_source_required_and_qualification_led_need_notes() -> None:
    def required(d: dict[str, Any]) -> None:
        g = _grade(d, "G4")
        g.update(roster_status="source_required", subjects=[], notes="")

    with pytest.raises(PackError, match="needs notes saying why"):
        parse_pack(_set(required))

    def explained(d: dict[str, Any]) -> None:
        g = _grade(d, "G4")
        g.update(roster_status="source_required", subjects=[], notes="Roster not yet verified.")
        g.pop("streams", None)

    pack = parse_pack(_set(explained))  # G4's subjects are all used by other grades too
    assert pack.subjects_for("G4") == ()
    spec = pack.grade_spec("G4")
    assert spec is not None and spec.roster_status == "source_required"


def test_every_stage_kind_is_known_and_ordered() -> None:
    assert STAGE_KINDS[0] == "early_childhood" and STAGE_KINDS[-1] == "senior_secondary"
    for pack in default_registry().packs():
        ranks = [STAGE_KINDS.index(s.kind) for s in pack.structure.stages]
        assert ranks == sorted(ranks), pack.pack_id


# =============================================================================================
# API
# =============================================================================================

_SECRET = "dev-only-not-secret"  # noqa: S105 (local-env dev secret)


def _auth() -> dict[str, str]:
    token = sign_hs256(
        {"sub": "u1", "role": "subject_author", "exp": int(time.time()) + 3600}, _SECRET
    )
    return {"Authorization": f"Bearer {token}"}


def test_api_structure_and_equivalence() -> None:
    c = TestClient(create_app(Settings(database_url="")))
    url = "/v1/studio/curriculum-packs/GB-ENG-NC/structure"
    assert c.get(url).status_code == 401
    body = c.get(url, headers=_auth()).json()
    assert body["pack_id"] == "GB-ENG-NC" and body["validation_status"] == "unvalidated"
    assert [s["kind"] for s in body["stages"]][-1] == "senior_secondary"
    y13 = body["grades"][-1]
    assert y13["key"] == "Y13" and y13["roster_status"] == "qualification_led"
    assert y13["equivalence"] == {"isced_level": 3, "school_year": 13}
    assert body["academic_calendar"]["year_start_month"] == 9
    assert body["provenance"]["sources"]
    assert c.get("/v1/studio/curriculum-packs/XX/structure", headers=_auth()).status_code == 404

    eq = "/v1/studio/grade-equivalence"
    one = c.get(f"{eq}?from_pack=PK-NCP&to_pack=GB-ENG-NC&grade=G4", headers=_auth()).json()
    assert one["equivalences"][0]["to"] == {"pack": "GB-ENG-NC", "grade": "Y4"}
    table = c.get(f"{eq}?from_pack=GB-ENG-NC&to_pack=PK-NCP", headers=_auth()).json()
    assert len(table["equivalences"]) == 14
    bad = c.get(f"{eq}?from_pack=PK-NCP&to_pack=GB-ENG-NC&grade=G13", headers=_auth())
    assert bad.status_code == 422 and bad.json()["code"] == "GRADE_EQUIVALENCE_UNAVAILABLE"
    assert c.get(f"{eq}?from_pack=XX&to_pack=PK-NCP", headers=_auth()).status_code == 404
    assert c.get(f"{eq}?from_pack=PK-NCP&to_pack=XX", headers=_auth()).status_code == 404
