"""The academic structure of a curriculum pack (pure-stdlib): stages, grades, equivalence.

docs/02-architecture/ACADEMIC_STRUCTURE.md. A pack describes its own journey from early childhood to
senior secondary as **data**:

- ordered **stages**, each of one platform-default structural *kind* (``STAGE_KINDS``) with a name
  the pack chooses (PK-NCP "Middle (Grades VI-VIII)", England "Key stage 3");
- ordered **grades**, each with a pack-local key and enrolment ``level``, a localized label, a
  typical age range, its stage, an **equivalence** index and a **roster status**;
- descriptive **assessment conventions** and **provenance** (cited sources and a validation status).

The equivalence index is platform-neutral: the ISCED 2011 level of the grade plus ``school_year``,
the number of years since the start of ISCED level 1 (primary): 1 = the first primary year, 0 = the
year before it, -1 the year before that. Two packs' grades are equivalent when their ``school_year``
is equal, so grade equivalence is *computed* from each pack's own data and never hard-coded per pair
(see ``equivalence.py``). Equivalence is structural (where a child of that age is in school), never
a claim that content, standards or qualifications are equivalent.

Nothing here is a claim that a curriculum is supported for learners; ``roster_status`` and
``validation_status`` say how much of the structure is sourced and whether qualified people have
validated it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

# Platform-default structural levels, in journey order. A pack names its stages freely but gives
# each one of these kinds, and kinds may never go backwards along the grade order.
STAGE_KINDS: tuple[str, ...] = (
    "early_childhood",  # early childhood / pre-primary education (ISCED 0)
    "kindergarten",  # the year(s) immediately before compulsory primary (ISCED 0)
    "primary",  # ISCED 1
    "middle",  # middle school / lower secondary (ISCED 2)
    "secondary",  # secondary (ISCED 2-3, e.g. Pakistan SSC, England key stage 4)
    "senior_secondary",  # senior / higher secondary (ISCED 3, e.g. Pakistan HSSC, England 16-19)
)

# How far a grade's subject roster is backed by a cited source.
ROSTER_SOURCED = "sourced"  # every listed subject comes from a cited source
ROSTER_SOURCE_REQUIRED = "source_required"  # the grade exists; its roster is not yet verified
ROSTER_QUALIFICATION_LED = "qualification_led"  # no national programme; study follows chosen
# qualifications (England 16-19), so the roster is empty by design
ROSTER_UNSPECIFIED = "unspecified"  # a schema-1 pack: no academic model was declared
ROSTER_STATUSES: tuple[str, ...] = (
    ROSTER_SOURCED,
    ROSTER_SOURCE_REQUIRED,
    ROSTER_QUALIFICATION_LED,
    ROSTER_UNSPECIFIED,
)
_DECLARABLE_ROSTER_STATUSES = ROSTER_STATUSES[:3]

# A subject's place in a grade.
REQUIREMENTS: tuple[str, ...] = (
    "compulsory",  # required of every learner in the grade (or in the named streams)
    "elective",  # chosen by the learner (or by the learner within a stream)
    "conditional",  # required only in some places or for some learners (named in ``note``)
    "statutory_other",  # required by law but outside the curriculum proper (England: RE, RSE)
)

ASSESSMENT_KINDS: tuple[str, ...] = (
    "formative",  # ongoing, not graded for progression
    "school_based",  # term / annual school assessment
    "national_check",  # a statutory national check (England: phonics screening, times tables)
    "national_test",  # national tests (England: key stage 2 tests)
    "external_examination",  # a board / awarding-body examination leading to a certificate
)

VALIDATION_UNVALIDATED = "unvalidated"
VALIDATION_VALIDATED = "validated"
VALIDATION_STATUSES: tuple[str, ...] = (VALIDATION_UNVALIDATED, VALIDATION_VALIDATED)

ISCED_LEVELS = range(0, 4)  # school education: ISCED 2011 levels 0-3


class PackError(ValueError):
    """A curriculum pack file is malformed or internally inconsistent."""


@dataclass(frozen=True)
class AgeRange:
    """Typical age of a learner during the grade, in whole years: ``min`` at the start of the year,
    ``max`` by its end. Descriptive only, never used to admit or exclude a child."""

    min: int
    max: int


@dataclass(frozen=True)
class Equivalence:
    """The platform-neutral position of a grade (module docstring)."""

    isced_level: int  # ISCED 2011 level, 0-3
    school_year: int  # years since the start of ISCED 1: 1 = first primary year, 0 = the one before


@dataclass(frozen=True)
class Stage:
    key: str
    kind: str  # one of STAGE_KINDS
    label: Mapping[str, str]  # locale -> name, e.g. {"en": "Key stage 1"}
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class Stream:
    """A group / pathway within a grade (Pakistan SSC "Sciences", HSSC "Pre-Medical")."""

    key: str
    label: Mapping[str, str]
    elective_choice: int | None = None  # the learner chooses this many electives from a list ...
    note: str = ""  # ... described here (with the source page) when not enumerated in the pack


@dataclass(frozen=True)
class SubjectEntry:
    key: str
    requirement: str  # one of REQUIREMENTS
    streams: tuple[str, ...] = ()  # empty = every learner in the grade; else only these streams
    note: str = ""


@dataclass(frozen=True)
class SubjectInfo:
    key: str
    label: Mapping[str, str]  # locale -> official subject name


@dataclass(frozen=True)
class GradeSpec:
    key: str  # pack-local key, e.g. "G4", "Y4", "KG"
    level: int  # pack-local enrolment level (the identity ``gradeLevel``), unique in the pack
    label: Mapping[str, str]  # short locale -> label, e.g. {"en": "Grade 4", "ur": "جماعت 4"}
    stage: str | None = None  # a Stage key (None only for schema-1 packs)
    name: Mapping[str, str] = field(default_factory=dict)  # optional long name
    typical_age: AgeRange | None = None
    equivalence: Equivalence | None = None
    roster_status: str = ROSTER_UNSPECIFIED
    subjects: tuple[SubjectEntry, ...] = ()
    streams: tuple[Stream, ...] = ()
    sources: tuple[str, ...] = ()
    notes: str = ""

    @property
    def subject_keys(self) -> tuple[str, ...]:
        return tuple(s.key for s in self.subjects)


@dataclass(frozen=True)
class SourceRef:
    id: str
    title: str
    publisher: str
    url: str
    accessed: str  # ISO date the source was read
    licence: str = ""  # as stated by the publisher, or "" when none is stated
    notes: str = ""


@dataclass(frozen=True)
class Provenance:
    validation_status: str  # one of VALIDATION_STATUSES
    sources: tuple[SourceRef, ...] = ()
    notes: str = ""

    def source(self, source_id: str) -> SourceRef | None:
        return next((s for s in self.sources if s.id == source_id), None)


@dataclass(frozen=True)
class AssessmentConvention:
    key: str
    kind: str  # one of ASSESSMENT_KINDS
    grades: tuple[str, ...]
    summary: str
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class AcademicStructure:
    stages: tuple[Stage, ...]
    grades: tuple[GradeSpec, ...]
    subjects: Mapping[str, SubjectInfo] = field(default_factory=dict)
    assessment_conventions: tuple[AssessmentConvention, ...] = ()
    provenance: Provenance = Provenance(VALIDATION_UNVALIDATED)

    def grade(self, key: str) -> GradeSpec | None:
        return next((g for g in self.grades if g.key == key), None)

    def grade_at_level(self, level: int) -> GradeSpec | None:
        return next((g for g in self.grades if g.level == level), None)

    def stage(self, key: str) -> Stage | None:
        return next((s for s in self.stages if s.key == key), None)

    def grades_in_stage(self, stage_key: str) -> tuple[GradeSpec, ...]:
        return tuple(g for g in self.grades if g.stage == stage_key)


# ---------------------------------------------------------------------------------------------
# Parsing (schema 2). Every check raises PackError with the pack source in the message.
# ---------------------------------------------------------------------------------------------


def _obj(value: Any, where: str, src: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PackError(f"{src}: {where} must be an object")
    return value


def _text(value: Any, where: str, src: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise PackError(f"{src}: {where} must be a non-empty string")
    return value


def _int(value: Any, where: str, src: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise PackError(f"{src}: {where} must be an integer")
    return value


def _keys(value: Any, where: str, src: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise PackError(f"{src}: {where} must be a list of non-empty strings")
    if len(set(value)) != len(value):
        raise PackError(f"{src}: {where} contains duplicates")
    return tuple(value)


def _unknown(data: Mapping[str, Any], allowed: set[str], where: str, src: str) -> None:
    extra = sorted(set(data) - allowed)
    if extra:
        raise PackError(f"{src}: {where} has unknown field(s) {extra}")


def parse_label(value: Any, where: str, src: str, locales: Sequence[str]) -> dict[str, str]:
    """A localized label: an object with a non-empty string for **every** pack locale."""
    data = _obj(value, where, src)
    for tag in data:
        if tag not in locales:
            raise PackError(f"{src}: {where} uses locale {tag!r} not declared in 'locales'")
    missing = [t for t in locales if t not in data]
    if missing:
        raise PackError(f"{src}: {where} has no text for locale(s) {missing}")
    return {t: _text(data[t], f"{where}.{t}", src) for t in locales}


def _check_source_ids(ids: Sequence[str], where: str, src: str, known: set[str]) -> None:
    for sid in ids:
        if sid not in known:
            raise PackError(f"{src}: {where} cites unknown source {sid!r}")


def parse_provenance(value: Any, src: str) -> Provenance:
    data = _obj(value, "provenance", src)
    _unknown(data, {"validation_status", "sources", "notes"}, "provenance", src)
    status = data.get("validation_status")
    if status not in VALIDATION_STATUSES:
        raise PackError(f"{src}: provenance.validation_status must be one of {VALIDATION_STATUSES}")
    raw = data.get("sources", [])
    if not isinstance(raw, list):
        raise PackError(f"{src}: provenance.sources must be a list")
    sources: list[SourceRef] = []
    for i, item in enumerate(raw):
        where = f"provenance.sources[{i}]"
        s = _obj(item, where, src)
        _unknown(s, {"id", "title", "publisher", "url", "accessed", "licence", "notes"}, where, src)
        url = _text(s.get("url"), f"{where}.url", src)
        if not url.startswith("https://"):
            raise PackError(f"{src}: {where}.url must be an https:// URL")
        sources.append(
            SourceRef(
                id=_text(s.get("id"), f"{where}.id", src),
                title=_text(s.get("title"), f"{where}.title", src),
                publisher=_text(s.get("publisher"), f"{where}.publisher", src),
                url=url,
                accessed=_text(s.get("accessed"), f"{where}.accessed", src),
                licence=_text(s.get("licence", ""), f"{where}.licence", src, allow_empty=True),
                notes=_text(s.get("notes", ""), f"{where}.notes", src, allow_empty=True),
            )
        )
    if len({s.id for s in sources}) != len(sources):
        raise PackError(f"{src}: provenance.sources has duplicate ids")
    notes = _text(data.get("notes", ""), "provenance.notes", src, allow_empty=True)
    return Provenance(validation_status=status, sources=tuple(sources), notes=notes)


def parse_structure(data: Mapping[str, Any], src: str, locales: Sequence[str]) -> AcademicStructure:
    """The academic model of a schema-2 pack (``stages``, ``subjects``, ``grades``, ...)."""
    provenance = parse_provenance(data.get("provenance"), src)
    known_sources = {s.id for s in provenance.sources}

    # Stages, in journey order.
    stages_raw = data.get("stages")
    if not isinstance(stages_raw, list) or not stages_raw:
        raise PackError(f"{src}: stages must be a non-empty list")
    stages: list[Stage] = []
    for i, item in enumerate(stages_raw):
        where = f"stages[{i}]"
        s = _obj(item, where, src)
        _unknown(s, {"key", "kind", "label", "sources"}, where, src)
        kind = s.get("kind")
        if kind not in STAGE_KINDS:
            raise PackError(f"{src}: {where}.kind must be one of {STAGE_KINDS}")
        sources = _keys(s.get("sources"), f"{where}.sources", src)
        _check_source_ids(sources, where, src, known_sources)
        stages.append(
            Stage(
                key=_text(s.get("key"), f"{where}.key", src),
                kind=kind,
                label=parse_label(s.get("label"), f"{where}.label", src, locales),
                sources=sources,
            )
        )
    if len({s.key for s in stages}) != len(stages):
        raise PackError(f"{src}: stages has duplicate keys")
    kind_rank = {k: i for i, k in enumerate(STAGE_KINDS)}
    for before, after in zip(stages, stages[1:], strict=False):
        if kind_rank[after.kind] < kind_rank[before.kind]:
            raise PackError(
                f"{src}: stage {after.key!r} ({after.kind}) comes after {before.key!r} "
                f"({before.kind}); stage kinds must follow the journey order"
            )
    stage_index = {s.key: i for i, s in enumerate(stages)}

    # Subject catalogue.
    subjects_raw = _obj(data.get("subjects"), "subjects", src)
    if not subjects_raw:
        raise PackError(f"{src}: subjects must not be empty")
    subjects: dict[str, SubjectInfo] = {}
    for key, info in subjects_raw.items():
        where = f"subjects[{key}]"
        entry = _obj(info, where, src)
        _unknown(entry, {"label"}, where, src)
        subjects[key] = SubjectInfo(
            key=key, label=parse_label(entry.get("label"), f"{where}.label", src, locales)
        )

    # Grades.
    grades_raw = data.get("grades")
    if not isinstance(grades_raw, list) or not grades_raw:
        raise PackError(f"{src}: grades must be a non-empty list")
    grades = tuple(
        _parse_grade(item, i, src, locales, stage_index, subjects, known_sources)
        for i, item in enumerate(grades_raw)
    )
    _check_grade_order(grades, stages, src)

    conventions = _parse_conventions(data.get("assessment_conventions"), src, grades, known_sources)
    used = {k for g in grades for k in g.subject_keys}
    unused = sorted(set(subjects) - used)
    if unused:
        raise PackError(f"{src}: subjects {unused} are in the catalogue but in no grade's roster")
    return AcademicStructure(
        stages=tuple(stages),
        grades=grades,
        subjects=subjects,
        assessment_conventions=conventions,
        provenance=provenance,
    )


_GRADE_FIELDS = {
    "key",
    "level",
    "stage",
    "label",
    "name",
    "typical_age",
    "equivalence",
    "roster_status",
    "subjects",
    "streams",
    "sources",
    "notes",
}


def _parse_grade(
    item: Any,
    i: int,
    src: str,
    locales: Sequence[str],
    stage_index: Mapping[str, int],
    catalogue: Mapping[str, SubjectInfo],
    known_sources: set[str],
) -> GradeSpec:
    where = f"grades[{i}]"
    g = _obj(item, where, src)
    _unknown(g, _GRADE_FIELDS, where, src)
    key = _text(g.get("key"), f"{where}.key", src)
    where = f"grade {key!r}"
    stage = g.get("stage")
    if stage not in stage_index:
        raise PackError(f"{src}: {where}: stage {stage!r} is not a declared stage")

    age = _obj(g.get("typical_age"), f"{where}.typical_age", src)
    _unknown(age, {"min", "max"}, f"{where}.typical_age", src)
    age_range = AgeRange(
        _int(age.get("min"), f"{where}.typical_age.min", src),
        _int(age.get("max"), f"{where}.typical_age.max", src),
    )
    if not 0 <= age_range.min < age_range.max <= 25:
        raise PackError(f"{src}: {where}: typical_age must satisfy 0 <= min < max <= 25")

    eq = _obj(g.get("equivalence"), f"{where}.equivalence", src)
    _unknown(eq, {"isced_level", "school_year"}, f"{where}.equivalence", src)
    equivalence = Equivalence(
        isced_level=_int(eq.get("isced_level"), f"{where}.equivalence.isced_level", src),
        school_year=_int(eq.get("school_year"), f"{where}.equivalence.school_year", src),
    )
    if equivalence.isced_level not in ISCED_LEVELS:
        raise PackError(f"{src}: {where}: equivalence.isced_level must be 0-3 (school education)")
    if (equivalence.isced_level == 0) != (equivalence.school_year <= 0):
        raise PackError(
            f"{src}: {where}: school_year <= 0 exactly when isced_level is 0 (pre-primary)"
        )

    status = g.get("roster_status")
    if status not in _DECLARABLE_ROSTER_STATUSES:
        raise PackError(
            f"{src}: {where}: roster_status must be one of {_DECLARABLE_ROSTER_STATUSES}"
        )
    sources = _keys(g.get("sources"), f"{where}.sources", src)
    _check_source_ids(sources, where, src, known_sources)
    if status == ROSTER_SOURCED and not sources:
        raise PackError(f"{src}: {where}: a sourced roster must cite at least one source")

    streams: list[Stream] = []
    for j, raw in enumerate(g.get("streams") or []):
        sw = f"{where}.streams[{j}]"
        s = _obj(raw, sw, src)
        _unknown(s, {"key", "label", "elective_choice", "note"}, sw, src)
        choice = s.get("elective_choice")
        if choice is not None and (_int(choice, f"{sw}.elective_choice", src) <= 0):
            raise PackError(f"{src}: {sw}.elective_choice must be positive")
        streams.append(
            Stream(
                key=_text(s.get("key"), f"{sw}.key", src),
                label=parse_label(s.get("label"), f"{sw}.label", src, locales),
                elective_choice=choice,
                note=_text(s.get("note", ""), f"{sw}.note", src, allow_empty=True),
            )
        )
    stream_keys = [s.key for s in streams]
    if len(set(stream_keys)) != len(stream_keys):
        raise PackError(f"{src}: {where}: duplicate stream keys")

    entries: list[SubjectEntry] = []
    raw_subjects = g.get("subjects")
    if not isinstance(raw_subjects, list):
        raise PackError(f"{src}: {where}.subjects must be a list")
    for j, raw in enumerate(raw_subjects):
        sw = f"{where}.subjects[{j}]"
        if isinstance(raw, str):
            raw = {"key": raw, "requirement": "compulsory"}
        s = _obj(raw, sw, src)
        _unknown(s, {"key", "requirement", "streams", "note"}, sw, src)
        skey = _text(s.get("key"), f"{sw}.key", src)
        if skey not in catalogue:
            raise PackError(f"{src}: {where}: subject {skey!r} is not in the subjects catalogue")
        requirement = s.get("requirement", "compulsory")
        if requirement not in REQUIREMENTS:
            raise PackError(f"{src}: {sw}.requirement must be one of {REQUIREMENTS}")
        in_streams = _keys(s.get("streams"), f"{sw}.streams", src)
        for st in in_streams:
            if st not in stream_keys:
                raise PackError(f"{src}: {where}: subject {skey!r} names unknown stream {st!r}")
        note = _text(s.get("note", ""), f"{sw}.note", src, allow_empty=True)
        if requirement == "conditional" and not note:
            raise PackError(f"{src}: {where}: conditional subject {skey!r} needs a note")
        entries.append(SubjectEntry(skey, requirement, in_streams, note))
    if len({e.key for e in entries}) != len(entries):
        raise PackError(f"{src}: {where}: duplicate subjects")
    if status == ROSTER_QUALIFICATION_LED and (entries or streams):
        raise PackError(f"{src}: {where}: a qualification-led grade lists no subjects or streams")
    if status == ROSTER_SOURCED and not entries:
        raise PackError(f"{src}: {where}: a sourced roster must list subjects")
    if status == ROSTER_SOURCE_REQUIRED and entries:
        raise PackError(
            f"{src}: {where}: roster_status source_required means no subject is listed yet"
        )
    notes = _text(g.get("notes", ""), f"{where}.notes", src, allow_empty=True)
    if status in (ROSTER_SOURCE_REQUIRED, ROSTER_QUALIFICATION_LED) and not notes:
        raise PackError(f"{src}: {where}: roster_status {status} needs notes saying why")

    return GradeSpec(
        key=key,
        level=_int(g.get("level"), f"{where}.level", src),
        label=parse_label(g.get("label"), f"{where}.label", src, locales),
        stage=stage,
        name=(parse_label(g["name"], f"{where}.name", src, locales) if "name" in g else {}),
        typical_age=age_range,
        equivalence=equivalence,
        roster_status=status,
        subjects=tuple(entries),
        streams=tuple(streams),
        sources=sources,
        notes=notes,
    )


def _check_grade_order(grades: Sequence[GradeSpec], stages: Sequence[Stage], src: str) -> None:
    keys = [g.key for g in grades]
    if len(set(keys)) != len(keys):
        raise PackError(f"{src}: grades has duplicate keys")
    levels = [g.level for g in grades]
    if levels != sorted(set(levels)):
        raise PackError(f"{src}: grade levels must be unique and increase along the grade order")
    order = {s.key: i for i, s in enumerate(stages)}
    stage_seq = [order[g.stage or ""] for g in grades]
    if stage_seq != sorted(stage_seq):
        raise PackError(f"{src}: grades must follow the stage order (each stage contiguous)")
    missing = [s.key for s in stages if s.key not in {g.stage for g in grades}]
    if missing:
        raise PackError(f"{src}: stage(s) {missing} have no grades")
    for before, after in zip(grades, grades[1:], strict=False):
        prev, cur = before.equivalence, after.equivalence
        if prev is None or cur is None:  # unreachable for parsed schema-2 grades
            raise PackError(f"{src}: grade {after.key!r} has no equivalence index")
        if cur.school_year != prev.school_year + 1:
            raise PackError(
                f"{src}: grade {after.key!r}: equivalence.school_year must follow "
                f"{before.key!r} by exactly one year"
            )
        if cur.isced_level < prev.isced_level:
            raise PackError(f"{src}: grade {after.key!r}: isced_level must not decrease")


def _parse_conventions(
    value: Any, src: str, grades: Sequence[GradeSpec], known_sources: set[str]
) -> tuple[AssessmentConvention, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise PackError(f"{src}: assessment_conventions must be a list")
    grade_keys = {g.key for g in grades}
    out: list[AssessmentConvention] = []
    for i, raw in enumerate(value):
        where = f"assessment_conventions[{i}]"
        c = _obj(raw, where, src)
        _unknown(c, {"key", "kind", "grades", "summary", "sources"}, where, src)
        kind = c.get("kind")
        if kind not in ASSESSMENT_KINDS:
            raise PackError(f"{src}: {where}.kind must be one of {ASSESSMENT_KINDS}")
        applies = _keys(c.get("grades"), f"{where}.grades", src)
        if not applies:
            raise PackError(f"{src}: {where}.grades must name at least one grade")
        for g in applies:
            if g not in grade_keys:
                raise PackError(f"{src}: {where} names unknown grade {g!r}")
        sources = _keys(c.get("sources"), f"{where}.sources", src)
        if not sources:
            raise PackError(f"{src}: {where} must cite a source")
        _check_source_ids(sources, where, src, known_sources)
        out.append(
            AssessmentConvention(
                key=_text(c.get("key"), f"{where}.key", src),
                kind=kind,
                grades=applies,
                summary=_text(c.get("summary"), f"{where}.summary", src),
                sources=sources,
            )
        )
    if len({c.key for c in out}) != len(out):
        raise PackError(f"{src}: assessment_conventions has duplicate keys")
    return tuple(out)


def legacy_structure(grade_keys: Sequence[str], locales: Sequence[str]) -> AcademicStructure:
    """The structure of a schema-1 pack: grades only, in order, enrolment level = position.

    Labels fall back to the key, and there are no stages, ages, equivalence or provenance, so such
    a pack takes no part in grade equivalence.
    """
    return AcademicStructure(
        stages=(),
        grades=tuple(
            GradeSpec(key=k, level=i, label=dict.fromkeys(locales, k))
            for i, k in enumerate(grade_keys)
        ),
    )


def _label_view(label: Mapping[str, str]) -> dict[str, str]:
    return {str(k): v for k, v in label.items()}


def structure_view(structure: AcademicStructure) -> dict[str, Any]:
    """The public, JSON-ready description of an academic structure (the structure API)."""
    prov = structure.provenance
    return {
        "validation_status": prov.validation_status,
        "stages": [
            {
                "key": s.key,
                "kind": s.kind,
                "label": _label_view(s.label),
                "grades": [g.key for g in structure.grades_in_stage(s.key)],
            }
            for s in structure.stages
        ],
        "grades": [
            {
                "key": g.key,
                "level": g.level,
                "stage": g.stage,
                "label": _label_view(g.label),
                "name": _label_view(g.name),
                "typical_age": (
                    {"min": g.typical_age.min, "max": g.typical_age.max} if g.typical_age else None
                ),
                "equivalence": (
                    {
                        "isced_level": g.equivalence.isced_level,
                        "school_year": g.equivalence.school_year,
                    }
                    if g.equivalence
                    else None
                ),
                "roster_status": g.roster_status,
                "subjects": [
                    {
                        "key": s.key,
                        "requirement": s.requirement,
                        "streams": list(s.streams),
                        "note": s.note,
                    }
                    for s in g.subjects
                ],
                "streams": [
                    {
                        "key": s.key,
                        "label": _label_view(s.label),
                        "elective_choice": s.elective_choice,
                        "note": s.note,
                    }
                    for s in g.streams
                ],
                "sources": list(g.sources),
                "notes": g.notes,
            }
            for g in structure.grades
        ],
        "subjects": {k: _label_view(v.label) for k, v in structure.subjects.items()},
        "assessment_conventions": [
            {
                "key": c.key,
                "kind": c.kind,
                "grades": list(c.grades),
                "summary": c.summary,
                "sources": list(c.sources),
            }
            for c in structure.assessment_conventions
        ],
        "provenance": {
            "notes": prov.notes,
            "sources": [
                {
                    "id": s.id,
                    "title": s.title,
                    "publisher": s.publisher,
                    "url": s.url,
                    "accessed": s.accessed,
                    "licence": s.licence,
                    "notes": s.notes,
                }
                for s in prov.sources
            ],
        },
    }
