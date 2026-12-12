"""Grade equivalence between curriculum packs (pure-stdlib), computed from each pack's own data.

docs/02-architecture/ACADEMIC_STRUCTURE.md §4. Every schema-2 grade declares an equivalence index
(``academic.Equivalence``): its ISCED 2011 level and ``school_year``, the years since the start of
ISCED 1. A grade in pack A corresponds to the grade in pack B with the **same school_year**, so no
pair of packs is ever mapped by hand and a new pack is comparable with every other as soon as it
ships. The result also reports whether the two grades share an ISCED level and how their typical
ages compare, because the same year of schooling can sit in different levels (Pakistan Grade 6 is
lower secondary, England Year 6 is primary).

Equivalence is structural only: where a child is in their schooling. It never says the content,
standards, assessment or qualifications of two grades are equivalent, and it is never used to
grant credit or skip content.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .academic import GradeSpec, PackError
from .packs import CurriculumPack

BASIS = "school_year"
DISCLAIMER = (
    "Structural position only (years of schooling from the start of primary, ISCED 2011). Not a "
    "statement that content, standards or qualifications are equivalent."
)


@dataclass(frozen=True)
class GradeEquivalence:
    from_pack: str
    from_grade: str
    to_pack: str
    to_grade: str | None  # None: the target pack has no grade at that school year
    school_year: int
    from_isced_level: int
    to_isced_level: int | None
    same_isced_level: bool
    ages_overlap: bool

    def view(self) -> dict[str, Any]:
        return {
            "from": {"pack": self.from_pack, "grade": self.from_grade},
            "to": {"pack": self.to_pack, "grade": self.to_grade},
            "basis": BASIS,
            "school_year": self.school_year,
            "isced_level": {"from": self.from_isced_level, "to": self.to_isced_level},
            "same_isced_level": self.same_isced_level,
            "ages_overlap": self.ages_overlap,
            "disclaimer": DISCLAIMER,
        }


def _indexed(pack: CurriculumPack, grade: GradeSpec) -> tuple[int, int]:
    if grade.equivalence is None:
        raise PackError(
            f"curriculum pack {pack.pack_id} declares no equivalence index for grade {grade.key!r} "
            "(schema-1 packs take no part in grade equivalence)"
        )
    return grade.equivalence.school_year, grade.equivalence.isced_level


def equivalent_grade(
    source: CurriculumPack, grade_key: str, target: CurriculumPack
) -> GradeEquivalence:
    """The grade of ``target`` at the same school year as ``grade_key`` of ``source``.

    Raises ``PackError`` for an unknown grade or a pack without equivalence data.
    """
    grade = source.grade_spec(grade_key)
    if grade is None:
        raise PackError(f"{grade_key!r} is not a grade of curriculum pack {source.pack_id}")
    year, level = _indexed(source, grade)
    match: GradeSpec | None = None
    for candidate in target.structure.grades:
        if _indexed(target, candidate)[0] == year:
            match = candidate
            break
    to_level = match.equivalence.isced_level if match and match.equivalence else None
    overlap = bool(
        match
        and grade.typical_age
        and match.typical_age
        and grade.typical_age.min < match.typical_age.max
        and match.typical_age.min < grade.typical_age.max
    )
    return GradeEquivalence(
        from_pack=source.pack_id,
        from_grade=grade.key,
        to_pack=target.pack_id,
        to_grade=match.key if match else None,
        school_year=year,
        from_isced_level=level,
        to_isced_level=to_level,
        same_isced_level=to_level == level,
        ages_overlap=overlap,
    )


def equivalence_table(source: CurriculumPack, target: CurriculumPack) -> list[GradeEquivalence]:
    """``equivalent_grade`` for every grade of ``source``, in its grade order."""
    return [equivalent_grade(source, g.key, target) for g in source.structure.grades]
