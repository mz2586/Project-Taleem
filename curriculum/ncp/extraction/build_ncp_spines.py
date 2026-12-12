"""Build curriculum/<GRADE>/spine.json (ECE, KG, G1..G12) from the extracted NCP 2022-23 documents.

This is a research build script, not part of the core-api package. It reads the raw extraction
files produced by the other scripts in this folder (see README.md) and writes one spine per grade.

Rules it enforces:
- Every objective comes from an official document, with its source id and page. Statements are
  short quotations (at most ``MAX_WORDS`` words) of the extracted SLO text and are marked
  ``text_verified: false``: they were machine-read (OCR / PDF tables) and no person has yet
  compared them with the source page.
- A subject with no machine-readable official source gets ``status: "source_required"`` and no
  objectives. Nothing is invented to fill it.
- Lesson plans are titles only, derived mechanically from the objective statement. Every lesson is
  ``not_started``. No lesson content is written here.
- Cross-grade prerequisites come only from the progression-grid layout (same grid row, nearest
  earlier grade); they are labelled as layout-derived.

Usage::

    python3 build_ncp_spines.py --raw <extraction workdir> --out <repo>/curriculum
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

ACCESSED = "2026-12-12"
SCHEMA = "taleem.curriculum-spine"
SCHEMA_VERSION = 2
GENERATOR = "curriculum/ncp/extraction/build_ncp_spines.py"
MAX_WORDS = 40
NCC = "https://ncc.gov.pk"
FILES = f"{NCC}/SiteImage/Misc/files"

NOTICE = (
    "GENERATED from official National Curriculum of Pakistan (NCP) 2022-23 documents by OCR / PDF "
    "table extraction. Objective statements are short quotations that have NOT been checked "
    "against the source pages by a person (text_verified: false). This is not an official NCC "
    "document and implies no NCC endorsement. NCP documents are (c) Ministry of Federal Education "
    "and Professional Training, all rights reserved; quotations here are for curriculum alignment "
    "only. Lesson plans are titles only: no lesson content exists for them."
)

# ----------------------------------------------------------------------------- sources register

SOURCES: dict[str, dict[str, Any]] = {
    "ncp-ece-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Early Childhood Education (ECE) "
        "Progression Grid",
        "url": f"{FILES}/1_%20NCP%20ECE%20PG.pdf",
        "landing_page": f"{NCC}/Detail/YTVkNGQ3MzItNTBlMC00OGY5LWI2NDctZTcyMGZhNTFiMDIz",
        "format": "scanned PDF with OCR text layer, 32 pages",
    },
    "ncp-ece-sg": {
        "title": "NCP ECE - Early Childhood Education - Suggested Guidelines (PDF metadata title "
        "'SNC- ECE - Final', created 2022-02-03)",
        "url": f"{FILES}/(link)%20Early%20Childhood%20Education%20(ECE)%20-%20Suggested%20"
        "Guidelines%20(1).pdf",
        "landing_page": f"{NCC}/Detail/YTVkNGQ3MzItNTBlMC00OGY5LWI2NDctZTcyMGZhNTFiMDIz",
        "format": "digital PDF with tables, 135 pages",
    },
    "ncp-english-pg": {
        "title": "National Curriculum of Pakistan 2022-23: English Progression Grid Grades 1-12",
        "url": f"{FILES}/2_%20NCP%20English%20PG%201-12.pdf",
        "landing_page": f"{NCC}/Detail/ZmI5MDMzYjktNzE1YS00NDBhLTkwNmMtZTdkZTFhOGU5M2Jm",
        "format": "scanned PDF, 165 pages",
    },
    "ncp-urdu-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Urdu Progression Grid Grades 1-12",
        "url": f"{FILES}/3_%20NCP%20Urdu%20PG%201-12.pdf",
        "landing_page": f"{NCC}/Detail/M2JiZTk0YzUtYjZmZi00N2ZmLThlZTEtYjVlMWEzZGRmN2I2",
        "format": "scanned PDF in Urdu (Nastaliq); OCR text layer is garbled, 77 pages",
    },
    "ncp-math-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Mathematics Progression Grid Grades 1-12",
        "url": f"{FILES}/4_%20NCP%20Mathematics%20PG%201-12.pdf",
        "landing_page": f"{NCC}/Detail/ZjgzYzg2MmMtZDc0Zi00NjEzLTk5ZmYtZGJiNjc5ODljOGUx",
        "format": "scanned PDF, 147 pages",
    },
    "ncp-islamiat-cg": {
        "title": "National Curriculum of Pakistan 2022-23: Islamiat curriculum guidelines / "
        "progression grid Grades 1-12 (linked as 'NCP-Islamiat Progression Grid Grade (1-12)')",
        "url": f"{FILES}/Islamiat%20Curriculum%20Guidlines.pdf",
        "landing_page": f"{NCC}/Detail/NTU5NTAzOTgtNGYxNi00MWM3LThhOTItNjJjNjUxNjU5Zjk4",
        "format": "scanned PDF in Urdu with no text layer, 283 pages",
    },
    "ncp-gk-pg": {
        "title": "National Curriculum of Pakistan 2022-23: General Knowledge Progression Grid "
        "Grades 1-3",
        "url": f"{FILES}/6_%20NCP%20GK%20PG(1).pdf",
        "landing_page": f"{NCC}/Detail/OTZhMWY0MjUtYWJhZi00ZjQ0LThiMmItZDc2OWMxMDQ3MjU2",
        "format": "scanned PDF, 25 pages",
    },
    "ncp-sst-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Social Studies Progression Grid "
        "Grades 4-5",
        "url": f"{FILES}/7_%20NCP%20SST%20PG.pdf",
        "landing_page": f"{NCC}/Detail/NzdiMDA5NTAtYmY4MS00MjMxLWI5YzYtODhjM2Q5MDRmM2Ji",
        "format": "scanned PDF, 17 pages",
    },
    "ncp-science-pg": {
        "title": "National Curriculum of Pakistan 2022-23: General Science Progression Grid "
        "Grades 4-8",
        "url": f"{FILES}/8_%20NCP%20Science%20PG%204-8.pdf",
        "landing_page": f"{NCC}/Detail/YzAzODAyMDAtNTYyMC00OWVkLTkzODctNDM0NDM5YmY1ZTYx",
        "format": "scanned PDF, 74 pages",
    },
    "ncp-history-pg": {
        "title": "National Curriculum of Pakistan 2022-23: History Progression Grid Grades 6-8",
        "url": f"{FILES}/11_%20NCP%20HISTORY%20PG.pdf",
        "landing_page": f"{NCC}/Detail/NDY3NDJiMGMtMGM4Zi00MzUzLWI1MzgtMDg5ZjhkMzE3NjZl",
        "format": "scanned PDF, 12 pages",
    },
    "ncp-geography-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Geography Progression Grid Grades 6-8",
        "url": f"{FILES}/10_%20NCP%20GEOGRAPHY%20PG.pdf",
        "landing_page": f"{NCC}/Detail/YjViMTlhZWQtMzg2MC00NDYzLWFmYTQtMjg3YjYwMTkzMGRk",
        "format": "scanned PDF, 13 pages",
    },
    "ncp-pakstudies-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Pakistan Studies Progression Grid "
        "Grades 9-12",
        "url": f"{FILES}/12_%20Pak%20Studies%20PG.pdf",
        "landing_page": f"{NCC}/Detail/YWYwN2Y4MjQtOGYxOC00NzQyLThlZTctYzFhNDliYmUxN2E0",
        "format": "scanned PDF, 18 pages",
    },
    "ncp-biology-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Biology Progression Grid Grades 9-12",
        "url": f"{FILES}/13_NCP%20Biology%20PG%209-%2012.pdf",
        "landing_page": f"{NCC}/Detail/YzZkMDc4NTQtYTczOC00NzNhLTllOTctYTFiNDZhZjQ1NzQ0",
        "format": "scanned PDF, 153 pages",
    },
    "ncp-chemistry-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Chemistry Progression Grid Grades 9-12",
        "url": f"{FILES}/14_%20NCP%20Chemistry%20PG%209%20-%2012.pdf",
        "landing_page": f"{NCC}/Detail/YzZkMDc4NTQtYTczOC00NzNhLTllOTctYTFiNDZhZjQ1NzQ0",
        "format": "scanned PDF, 189 pages",
    },
    "ncp-physics-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Physics Progression Grid Grades 9-12",
        "url": f"{FILES}/15_%20NCP%20Physics%20PG%209-%2012.pdf",
        "landing_page": f"{NCC}/Detail/YzZkMDc4NTQtYTczOC00NzNhLTllOTctYTFiNDZhZjQ1NzQ0",
        "format": "scanned PDF, 104 pages",
    },
    "ncp-cs-pg": {
        "title": "National Curriculum of Pakistan 2022-23: Computer Science Grades 6-12 "
        "(progression grid; hosted by FBISE)",
        "url": "https://www.fbise.edu.pk/Curriculum/22-23/9_%2012%20NCP%20Computer%20Science%20PG.pdf",
        "landing_page": "https://www.fbise.edu.pk/curriculum_model_paper.php",
        "format": "scanned PDF, 19 pages",
    },
    "ncc-cs-af": {
        "title": "NCC SLO Assessment Frameworks, Computer Science Grades 9, 10, 11, 12 "
        "(column 'NCP (2022)-SLOs description')",
        "url": f"{FILES}/Final%20CS%20NCP%20SLO%20Assessment%20Framework%209.pdf",
        "landing_page": f"{NCC}/Detail/NDY3NjdiMmYtZGU2NC00ZDI5LWEyZTMtOTQ5MjJlODM1M2Yz",
        "format": "digital PDF tables (one file per grade 9-12)",
    },
    "ncp-re": {
        "title": "National Curriculum of Pakistan 2022-23: Religious Education Grades 1-12 "
        "(Bahai, Buddhism, Christianity, Hinduism, Kalasha, Sikhism, Zoroastrianism)",
        "url": f"{FILES}/RE.pdf",
        "landing_page": f"{NCC}/Detail/MzZiMGJmMDMtZGRiNS00OTNhLWE1M2ItMGZkN2U4NWZiZDM1",
        "format": "digital PDF, 140 pages",
    },
    "ncc-islamiat-af": {
        "title": "NCC Islamiat Assessment Frameworks (1-5), (6-8) and 'Final Islamiat NCP SLOs' "
        "Grades 9, 10, 11-12",
        "url": f"{FILES}/Islamiat%20Assessment%20Framework%20(1-5).pdf",
        "landing_page": f"{NCC}/Detail/Y2Y4NDVkODYtNzQ4Mi00ZWVhLWE2ZjQtMmRjNWI3ZTBiYTM2",
        "format": "PDF in Urdu; extracted text has broken glyph order",
    },
    "ncc-urdu-af": {
        "title": "NCC Urdu Assessment Framework (1-5)",
        "url": f"{FILES}/Urdu%20Assessment%20Framework%20(1-5).pdf",
        "landing_page": f"{NCC}/Detail/ZmZjY2NmN2UtYTg5Ny00NGUzLTg5ZmQtMGY4MGI2YmFkY2Nm",
        "format": "PDF in Urdu; extracted text has broken glyph order",
    },
    "ncp-2026-general-science-9-12": {
        "title": "NCP-2026 General Science Grade 9-12 (Rationalized Curricula 2026)",
        "url": f"{FILES}/General%20Science.pdf",
        "landing_page": f"{NCC}/Detail/YmFhODM2NTQtMmI1Mi00MGE5LWE3YTUtNTM4Y2U3ZGY4OGJi",
        "format": "PDF (located, not downloaded in this pass)",
    },
    "sos-2025": {
        "title": "Scheme of Studies (notified 2025), Ministry of Federal Education and "
        "Professional Training",
        "url": f"{FILES}/SoS%20notified%202025.pdf",
        "landing_page": f"{NCC}/Detail/NjMwMzUxZTgtZDU3ZC00ODg3LTkxZmItNzAzNmMyZWYyZmQy",
        "format": "PDF, 68 pages",
    },
    "fbise-slo-exam": {
        "title": "FBISE: SLOs-Based Examination page (links the NCP 2022-23 progression grids and "
        "SSC/HSSC assessment frameworks)",
        "url": "https://www.fbise.edu.pk/curriculum_model_paper.php",
        "landing_page": "https://www.fbise.edu.pk/curriculum_model_paper.php",
        "format": "web page",
    },
}
for _sid, _s in SOURCES.items():
    _s["id"] = _sid
    _s["publisher"] = (
        "Federal Board of Intermediate and Secondary Education"
        if _sid == "fbise-slo-exam"
        else "National Curriculum Council Secretariat, Ministry of Federal Education and "
        "Professional Training, Government of Pakistan"
    )
    _s["accessed"] = ACCESSED

# ----------------------------------------------------------------------------- domain titles

MATH_1_8 = {
    "A": "Numbers and Operations",
    "B": "Algebra",
    "C": "Measurement",
    "D": "Geometry",
    "E": "Statistics and Probability",
}
MATH_9_12 = {"A": "Numbers and Algebra", "B": "Geometry", "C": "Information Handling"}
ENG_COMPETENCY = {
    "A": "Oral Communication Skills",
    "B": "Reading and Critical Thinking",
    "C": "Vocabulary and Grammar",
    "D": "Writing",
}
ENG_STRANDS = {
    "A1": "Listening and Viewing",
    "A2": "Listening and Speaking Readiness",
    "A3": "Listening and Speaking for Different Purposes",
    "A4": "Listening and Speaking for different audience",
    "B1": "Reading Readiness and Fluency",
    "B2": "Reading for Understanding",
    "B3": "Reading for Meaning",
    "C1": "Vocabulary",
    "C2": "Grammar",
    "C3": "Punctuation",
    "C4": "Tenses",
    "C5": "Sentence Structure",
    "D1": "Writing Readiness and Spelling",
    "D2": "Writing for Understanding",
    "D3": "Writing for Meaning",
    "D4": "Various Text Types",
}
ENG_STRANDS_9_12 = {
    **ENG_STRANDS,
    "A3": "Listening and Speaking for Different Purposes and Audiences",
    "A4": "Listening and Speaking for different audiences",
    "D1": "Writing Readiness and Fluency",
}
SCIENCE = {"A": "Life Science", "B": "Physical Science", "C": "Earth and Space Science"}
GK = {
    "A": "Discovering Self And Immediate Environment",
    "B": "Ethics And Values",
    "C": "Responsible Citizenship",
    "D": "Patriotism And Knowledge Of Country",
    "E": "Goods And Services",
    "F": "Life Sciences",
    "G": "Physical Sciences",
    "H": "Earth And Space Science",
}
SST = {
    "A": "Citizenship",
    "B": "Culture and Diversity",
    "C": "State and Government",
    "D": "History",
    "E": "Geography",
    "F": "Economics",
}
HISTORY = {
    "A": "Knowledge and Understanding of Events, People and Changes in Past",
    "B": "Cause and Effect of Events and Changes of the Past",
    "C": "Difference, Links, and Comparisons within and across the Study Periods",
    "D": "Historical Enquiry and Interpretation",
}
GEOGRAPHY = {"A": "Physical Geography", "B": "Human Geography", "C": "Environmental Geography"}
PAKST_DOMAIN = {
    "A": "History of Pakistan",
    "B": "Geography of Pakistan",
    "C": "Resources and Economic Development of Pakistan",
    "D": "Cultural Diversity in Pakistan",
    "E": "Constitution of Pakistan",
    "F": "Pakistan and International Affairs",
}
PAKST_STANDARD = {
    "A1": "Ideological Basis, Struggle, Creation and the Political Developments in Pakistan",
    "B1": "Land of Pakistan",
    "B2": "The Natural Topography and Vegetation of Pakistan",
    "B3": "Climate of Pakistan and Environmental Hazards",
    "C1": "Water, Mineral and Power Resources",
    "C2": "Population Structure, Growth, Employment and Industry",
    "C3": "Agriculture, Livestock and Fisheries",
    "C4": "Transport, Trade and Telecommunication",
    "D1": "Society, Culture and National Integration",
    "D2": "Recreation - Sports and Tourism",
    "E1": "Constitution of Pakistan",
    "E2": "Citizenship",
    "F1": "Foreign Policy of Pakistan",
    "F2": "Pakistan and International Organizations",
}
BIOLOGY = {
    "A": "Nature of Science in Biology",
    "B": "Evolution and Biodiversity Classification",
    "C": "Molecular Biology",
    "D": "Cells and Subcellular Organelles",
    "E": "Tissue, Organs and Systems",
    "F": "Metabolism",
    "G": "Nervous System",
    "H": "Reproduction and Inheritance",
    "I": "Disease and Immunity",
    "J": "Biotechnology",
    "K": "Biostatistics and Data Handling",
    "L": "Structural Biology and Computational Biology",
    "N": "Ecology",
    "O": "Prokaryotes, Protists and Fungi",
    "P": "Acellular life",
    "Q": "Plants",
    "R": "Human Physiology",
    "T": "Pharmacological Drugs",
    "U": "Climate Change",
    "V": "Selected Topics",
    "X": "Experimentation Skills",
}
CHEMISTRY = {
    "A": "Nature of Science in Chemistry",
    "B": "Physical Chemistry",
    "C": "Inorganic Chemistry",
    "D": "Environmental Chemistry",
    "E": "Organic Chemistry",
    "F": "Empirical Data Collection and Analysis",
    "G": "Lab and Practical Skills",
}
PHYSICS = {
    "A": "Measurement",
    "B": "Mechanics",
    "C": "Heat and Thermodynamics",
    "D": "Waves",
    "E": "Electricity and Magnetism",
    "F": "Modern Physics",
    "G": "Nature of Science",
    "H": "Experimentation Skills",
    # The grid places these SLOs under 'Domain H: Experimentation Skills' (p.94) but codes them
    # P-11-N-xx / P-12-N-xx. Kept as printed.
    "N": "Experimentation Skills (printed under Domain H; SLO codes use 'N')",
}
CS_6_8 = {
    "A": "ICT Fundamentals",
    "B": "Digital Skills",
    "C": "Algorithmic Thinking and Problem Solving",
    "D": "Programming",
    "E": "Digital Citizenship",
    "F": "Entrepreneurship in Digital Age",
}
CS_9_12 = {
    "A": "Computer Systems",
    "B": "Computational Thinking & Algorithms",
    "C": "Programming Fundamentals",
    "D": "Data and Analysis",
    "E": "Applications of Computer Science",
    "F": "Impacts of Computing",
    "G": "Digital Literacy",
    "H": "Entrepreneurship in the Digital Age",
}

# raw extraction name, code prefix, source id, grades covered, unit mode, title lookup
DOCS: dict[str, dict[str, Any]] = {
    "math": {"raw": "math_pg", "prefix": "M", "source": "ncp-math-pg", "grades": range(1, 13)},
    "english": {"raw": "eng_pg", "prefix": "E", "source": "ncp-english-pg", "grades": range(1, 13)},
    "gk": {"raw": "gk_pg", "prefix": "GK", "source": "ncp-gk-pg", "grades": range(1, 4)},
    "social_studies": {"raw": "sst_pg", "prefix": "SS", "source": "ncp-sst-pg", "grades": range(4, 6)},
    "science": {
        "raw": "sci_pg",
        "prefix": "S",
        "source": "ncp-science-pg",
        "grades": range(4, 9),
    },
    "history": {"raw": "hist_pg", "prefix": "H", "source": "ncp-history-pg", "grades": range(6, 9)},
    "geography": {
        "raw": "geog_pg",
        "prefix": "G",
        "source": "ncp-geography-pg",
        "grades": range(6, 9),
    },
    "pak_studies": {
        "raw": "pakst_pg",
        "prefix": "PS",
        "source": "ncp-pakstudies-pg",
        "grades": range(9, 13),
    },
    "biology": {"raw": "bio_pg", "prefix": "B", "source": "ncp-biology-pg", "grades": range(9, 13)},
    "chemistry": {
        "raw": "chem_pg",
        "prefix": "C",
        "source": "ncp-chemistry-pg",
        "grades": range(9, 13),
    },
    "physics": {"raw": "phy_pg", "prefix": "P", "source": "ncp-physics-pg", "grades": range(9, 13)},
    "computer": {
        "raw": "cs_pg",
        "prefix": "CS",
        "source": "ncp-cs-pg",
        "grades": range(6, 13),
    },
}

SUBJECT_TITLES = {
    "math": "Mathematics",
    "english": "English",
    "urdu": "Urdu",
    "islamiat_ethics": "Islamiat / Religious Education for minorities (replaces Ethics)",
    "nazra_quran_ethics": "Nazra Quran / Ethics for minorities",
    "quran_translation_ethics": "Translation of the Holy Quran / Ethics for minorities",
    "gk": "General Knowledge",
    "social_studies": "Social Studies",
    "science": "General Science",
    "history": "History",
    "geography": "Geography",
    "pak_studies": "Pakistan Studies",
    "biology": "Biology",
    "chemistry": "Chemistry",
    "physics": "Physics",
    "computer": "Computer Science",
}
SUBJECT_ABBR = {
    "math": "MATH",
    "english": "ENG",
    "gk": "GK",
    "social_studies": "SST",
    "science": "SCI",
    "history": "HIS",
    "geography": "GEO",
    "pak_studies": "PST",
    "biology": "BIO",
    "chemistry": "CHE",
    "physics": "PHY",
    "computer": "CS",
}

# Subjects per grade, as listed in the Scheme of Studies (notified 2025), pp. 18-20, 27, 37 of
# the PDF. Science-group electives are listed for Grades 9-12.
COVERED = {
    "english", "urdu", "math", "islamiat_ethics", "nazra_quran_ethics",
    "quran_translation_ethics", "gk", "science", "social_studies", "history", "geography",
    "computer", "physics", "chemistry", "biology", "pak_studies",
}
# The progression grid has Pakistan Studies SLOs for every grade 9-12 although the pack examines
# it in 10 and 12; those grades keep the sourced SLOs and the inventory flags the mismatch.
EXTRA = {9: ["pak_studies"], 11: ["pak_studies"]}


def load_pack(path: Path) -> dict[str, Any]:
    pack = json.loads(path.read_text())
    return {g["key"]: g for g in pack["grades"]}


def roster_for(pack: dict[str, Any], grade: int) -> list[str]:
    g = pack[f"G{grade}"]
    keys = [x["key"] for x in g["subjects"] if x["key"] in COVERED]
    if grade > 5:  # Social Studies in lieu of History & Geography is a Sindh-only variant
        keys = [k for k in keys if k != "social_studies"]
    return keys + [k for k in EXTRA.get(grade, []) if k not in keys]


SOS_PAGES = {1: 18, 2: 18, 3: 18, 4: 19, 5: 19, 6: 20, 7: 20, 8: 20, 9: 27, 10: 27, 11: 37, 12: 37}
SOS_NOTES = {
    9: "SoS 2025 (p.27, Sciences group): Islamiat is examined in Grade IX and Pakistan Studies in "
    "Grade X; Physics, Chemistry and Biology or Computer Science are electives.",
    10: "SoS 2025 (p.27, Sciences group): Islamiat is examined in Grade IX and Pakistan Studies "
    "in Grade X; Physics, Chemistry and Biology or Computer Science are electives.",
    11: "SoS 2025 (p.37): Islamiat in Grade XI, Pakistan Studies in Grade XII; three electives "
    "per group (e.g. Pre-Engineering, Pre-Medical, Computer Science).",
    12: "SoS 2025 (p.37): Islamiat in Grade XI, Pakistan Studies in Grade XII; three electives "
    "per group (e.g. Pre-Engineering, Pre-Medical, Computer Science).",
}

SOURCE_REQUIRED: dict[str, dict[str, Any]] = {
    "urdu": {
        "reason": "The official Urdu progression grid is a scanned Urdu (Nastaliq) document. Its "
        "OCR text layer is garbled and the available OCR engine does not read Urdu, so the SLO "
        "statements could not be extracted without inventing text.",
        "needed": "An Urdu reader transcribes the Urdu SLOs (codes U-GG-X-NN) for this grade from "
        "the official grid, then a second person checks the transcription against the page.",
        "located_documents": ["ncp-urdu-pg", "ncc-urdu-af"],
    },
    "islamiat_ethics": {
        "reason": "The official Islamiat curriculum guidelines are a scanned Urdu document with no "
        "text layer, and the Islamiat assessment-framework PDFs produce Urdu text in broken glyph "
        "order. No SLO could be extracted without inventing text.",
        "needed": "A qualified Islamiat reviewer (scholar) transcribes the SLOs for this grade, "
        "including the Nazra Quran (Grades 1-5) / Translation of the Holy Quran (Grades 6-12) "
        "surah lists named in the Scheme of Studies, and a second person checks them.",
        "located_documents": ["ncp-islamiat-cg", "ncc-islamiat-af", "ncp-re", "sos-2025"],
        "also_required": "Religious Education (seven religions) for minority students: the official RE standards (ncp-re) are machine-readable but were not extracted in this pass.",
    },
    "nazra_quran_ethics": {
        "reason": "Nazra Quran (Grades 1-5) is a separate compulsory subject in the Scheme of "
        "Studies; its grade-wise portions are given in Urdu in the Scheme of Studies and the "
        "Islamiat guidelines, neither of which could be machine-read.",
        "needed": "A qualified reviewer records the grade's Nazra portion and the Ethics "
        "alternative for minority students from the official documents.",
        "located_documents": ["sos-2025", "ncp-islamiat-cg"],
    },
    "quran_translation_ethics": {
        "reason": "Translation of the Holy Quran (Grades 6-12) is a separate compulsory subject; "
        "the surah lists per grade are in the Scheme of Studies (Urdu/Arabic text) and the "
        "Islamiat guidelines (scanned Urdu).",
        "needed": "A scholar records the grade's surah list and learning outcomes from the "
        "official documents and a second person checks them.",
        "located_documents": ["sos-2025", "ncp-islamiat-cg"],
    },
    "science": {
        "reason": "General Science for Grades 9-12 (Humanities group) has an NCP-2026 rationalized "
        "curriculum on ncc.gov.pk; it was located but not downloaded or extracted in this pass.",
        "needed": "Extract the Grade 9-12 General Science SLOs from the official document.",
        "located_documents": ["ncp-2026-general-science-9-12"],
    },
}

ECE_FORMATS: dict[str, dict[str, Any]] = {
    "A": {
        "format": "circle-time talk and role play",
        "modality": ["oral", "audio", "movement"],
    },
    "B": {
        "format": "stories, rhymes and sound games (audio-first)",
        "modality": ["audio", "oral", "picture-book"],
    },
    "C": {
        "format": "hands-on counting, sorting and comparing with objects",
        "modality": ["manipulatives", "oral"],
    },
    "D": {
        "format": "explore and talk (real objects, pictures, outdoors)",
        "modality": ["real-objects", "oral", "outdoor"],
    },
    "E": {"format": "routine practice, songs and role play", "modality": ["oral", "song", "role-play"]},
    "F": {
        "format": "make and perform (drawing, craft, music, drama)",
        "modality": ["art-materials", "music", "movement"],
    },
    "G": {"format": "movement games and hand-skill play", "modality": ["movement", "manipulatives"]},
}
ECE_SUBJECT_KEYS = {
    "A": "personal_social_emotional",
    "B": "language_literacy",
    "C": "mathematical_concepts",
    "D": "world_around_us",
    "E": "health_hygiene_safety",
    "F": "creative_arts",
    "G": "physical_development",
}

# NCP ECE learning area -> PK-NCP pack ECE/KG subject keys. The pack (Scheme of Studies) lists
# Literacy (Urdu, English) and Numeracy as core; the other areas are co-curricular there.
ECE_PACK_SUBJECTS: dict[str, list[str]] = {
    "personal_social_emotional": [],
    "language_literacy": ["urdu", "english"],
    "mathematical_concepts": ["math"],
    "world_around_us": [],
    "health_hygiene_safety": [],
    "creative_arts": [],
    "physical_development": [],
}

# ----------------------------------------------------------------------------- text helpers

_JUNK = [
    (re.compile(r"Student'?s?\s+[Ll]earning\s+[Oo]utcomes?:?"), " "),
    (re.compile(r"\bGrade\s+\d{1,2}\s*$"), " "),
    (re.compile(r"\s+[•●]\s*$"), " "),
    (re.compile(r"^[\s:;,.•●|\-–]+"), ""),
]


def clean(text: str) -> str:
    s = " ".join(text.replace("|", " ").split())
    for rx, rep in _JUNK:
        s = rx.sub(rep, s).strip()
    return " ".join(s.split())


def quote(text: str) -> tuple[str, bool]:
    words = text.split()
    if len(words) <= MAX_WORDS:
        return text, False
    return " ".join(words[:MAX_WORDS]).rstrip(",;:") + " …", True


def quality_flags(text: str, pages: list[int]) -> list[str]:
    flags = []
    if not text:
        flags.append("statement_not_extracted")
    elif len(text.split()) < 5:
        flags.append("statement_possibly_incomplete")
    if re.search(r"[^\x00-\x7F‘’“”–—•…°±×÷²³√πθΔΩμ½¼¾→←≤≥≠·αβγλσ€£]", text):
        flags.append("ocr_unusual_characters")
    if len(pages) > 2:
        flags.append("spans_multiple_pages")
    return flags


_TITLE_PREFIX = re.compile(
    r"^(students\s+(will|should|can)\s+(be\s+able\s+to\s+)?|be\s+able\s+to\s+|the\s+learner\s+can\s+)",
    re.I,
)


def lesson_title(statement: str | None, code: str) -> str:
    if not statement:
        return f"{code} (title pending: statement not yet transcribed)"
    s = _TITLE_PREFIX.sub("", statement).strip()
    for sep in (";", ":", " (", " e.g", " i.e", ". "):
        i = s.find(sep)
        if i > 12:
            s = s[:i]
    words = s.split()
    title = " ".join(words[:9]).rstrip(",.;:-")
    if len(words) > 9:
        title += " …"
    return title[:1].upper() + title[1:]


def norm_code(raw: str, prefix: str, strand_codes: bool) -> str | None:
    code = raw.split("#")[0]
    m = re.fullmatch(rf"({prefix})-(\d\d)-([A-Z])(\d?)-?(\d\d|ADD)", code)
    if not m:
        return None
    p, g, letter, digit, num = m.groups()
    if strand_codes:
        if not digit:
            return None
        return f"{p}-{g}-{letter}{digit}-{num}"
    if digit:
        return None  # e.g. "A221": unreadable
    return f"{p}-{g}-{letter}-{num}"


# ----------------------------------------------------------------------------- extraction loaders


def load_coded(raw: Path, key: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Merge Vision-OCR extraction with the PDF text-layer extraction (fallback)."""
    doc = DOCS[key]
    strand_codes = key in ("english", "pak_studies")
    anomalies: list[str] = []
    primary = json.loads((raw / "ext2" / f"{doc['raw']}.json").read_text())
    fallback_path = raw / "ext" / f"{doc['raw']}.json"
    fallback = json.loads(fallback_path.read_text()) if fallback_path.exists() else {"slos": {}}
    rows: list[dict[str, Any]] = []
    seen: dict[str, int] = defaultdict(int)

    def add(rawkey: str, v: dict[str, Any], via: str) -> None:
        code = norm_code(rawkey, doc["prefix"], strand_codes)
        if code is None:
            anomalies.append(f"{doc['raw']}: unreadable code '{rawkey}' (p.{v['page']}) skipped")
            return
        grade = int(code.split("-")[1])
        if grade not in doc["grades"]:
            anomalies.append(
                f"{SOURCES[doc['source']]['title']}: code {code} (p.{v['page']}) lies outside the "
                f"grades this document covers; not assigned to any grade"
            )
            return
        seen[code] += 1
        rows.append(
            {
                "code": code,
                "occurrence": seen[code],
                "text": clean(v.get("text", "")),
                "pages": v.get("pages", [v["page"]]),
                "page": v["page"],
                "col": v.get("col"),
                "row": v.get("row"),
                "via": via,
            }
        )

    for k in primary["order"]:
        add(k, primary["slos"][k], "apple-vision-ocr")
    have = {r["code"] for r in rows}
    for k, v in fallback["slos"].items():
        code = norm_code(k, doc["prefix"], strand_codes)
        if code and code not in have and "#" not in k:
            add(k, v, "pdf-text-layer")
            have.add(code)
    # Codes that share one cell (e.g. E-03/E-04/E-05 with one statement): fill empties from the
    # next non-empty statement in the same cell.
    cells: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        cells[(r["page"], r["col"], r["row"])].append(r)
    for group in cells.values():
        for i, r in enumerate(group):
            if len(r["text"]) <= 2:
                nxt = next((g for g in group[i + 1 :] if len(g["text"]) > 2), None)
                if nxt is not None:
                    r["text"] = nxt["text"]
                    r["shared_statement_with"] = nxt["code"]
    return rows, anomalies


def load_cs_af(raw: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for x in json.loads((raw / "ext2" / "cs.json").read_text()):
        if x["file_grade"] in ("09", "10", "11", "12") and x["text"]:
            out.setdefault(x["code"], clean(x["text"]))
    return out


# ----------------------------------------------------------------------------- builders


def unit_of(key: str, code: str, grade: int) -> tuple[str, str, str]:
    """(unit suffix, source reference, title) for a coded SLO."""
    part = code.split("-")[2]
    letter = part[0]
    if key == "english":
        strands = ENG_STRANDS_9_12 if grade >= 9 else ENG_STRANDS
        return (
            part,
            f"Competency {letter}, {part}",
            f"{ENG_COMPETENCY[letter]}: {strands.get(part, part)}",
        )
    if key == "pak_studies":
        return (
            part,
            f"Domain {letter}, Standard {part[1:]}",
            f"{PAKST_DOMAIN[letter]}: {PAKST_STANDARD.get(part, 'Standard ' + part[1:])}",
        )
    table: dict[str, str] = {
        "math": MATH_9_12 if grade >= 9 else MATH_1_8,
        "gk": GK,
        "social_studies": SST,
        "science": SCIENCE,
        "history": HISTORY,
        "geography": GEOGRAPHY,
        "biology": BIOLOGY,
        "chemistry": CHEMISTRY,
        "physics": PHYSICS,
        "computer": CS_9_12 if grade >= 9 else CS_6_8,
    }[key]
    return letter, f"Domain {letter}", table.get(letter, f"Domain {letter} (title not captured)")


def taleem_assessment(grade: int, key: str) -> list[dict[str, Any]]:
    reqs: list[dict[str, Any]] = [
        {
            "kind": "formative-mastery",
            "basis": "taleem-policy",
            "rule": "Each required objective needs a reviewed pool of at least 5 items; mastery is "
            "confirmed at 4 of the last 5 distinct items (Taleem mastery model, "
            "curriculum/grade-4/GRADE4_PACKAGE.md section 2).",
        },
        {
            "kind": "unit-check",
            "basis": "taleem-policy",
            "rule": "One unit check covering every required objective of the unit; only "
            "auto-markable items are scored, open answers are never marked by the system.",
        },
    ]
    if grade >= 9:
        reqs.append(
            {
                "kind": "board-alignment",
                "basis": "source",
                "source_id": "fbise-slo-exam",
                "rule": "FBISE examines SSC/HSSC against NCP 2022-23 SLOs; summative items must be "
                "checked against the subject's NCC/FBISE SLO-based assessment framework.",
            }
        )
    if key in ("physics", "chemistry", "biology", "computer") and grade >= 6:
        reqs.append(
            {
                "kind": "practical",
                "basis": "source",
                "source_id": "sos-2025",
                "rule": "The Scheme of Studies allocates theory and practical marks for this "
                "subject; practical objectives need a supervised or simulated practical route.",
            }
        )
    return reqs


REVIEW_BASE = [
    "verify each extracted statement against the cited source page",
    "subject_expert",
    "instructional_designer",
    "a11y_specialist",
    "language_editor",
    "safety_officer",
]


def build_coded_subject(
    grade: int, key: str, rows: list[dict[str, Any]], cs_af: dict[str, str]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    doc = DOCS[key]
    gtag = f"{grade:02d}"
    mine = [r for r in rows if r["code"].split("-")[1] == gtag]
    abbr = SUBJECT_ABBR[key]
    gk = f"G{grade}"
    objectives: list[dict[str, Any]] = []
    units: dict[str, dict[str, Any]] = {}
    add_counter: dict[str, int] = defaultdict(int)
    for r in mine:
        code = r["code"]
        oid = code
        flags: list[str] = []
        if code.endswith("ADD"):
            add_counter[code] += 1
            oid = f"{code}.{add_counter[code]}"
        elif r["occurrence"] > 1:
            oid = f"{code}.dup{r['occurrence']}"
            flags.append("duplicate_code_in_source_or_ocr")
        text = r["text"]
        text_source = r["via"]
        if key == "computer" and grade >= 9 and len(text.split()) < 5 and code in cs_af:
            text, text_source = cs_af[code], "ncc-cs-assessment-framework"
        advanced = code.endswith("ADD") or text.endswith("*")
        flags += quality_flags(text, r["pages"])
        statement, truncated = quote(text) if text else ("", False)
        suffix, ref, title = unit_of(key, code, grade)
        ukey = f"{gk}-{abbr}-{suffix}"
        unit = units.setdefault(
            ukey,
            {"key": ukey, "source_ref": ref, "title": title, "objectives": []},
        )
        unit["objectives"].append(oid)
        obj = {
            "id": oid,
            "code": code,
            "subject_key": key,
            "unit": ukey,
            "statement": statement or None,
            "statement_form": "quotation",
            "statement_truncated": truncated,
            "advanced": advanced,
            "source_id": doc["source"],
            "source_page": r["page"],
            "source_pages": r["pages"],
            "text_source": text_source,
            "text_verified": False,
            "extraction_flags": flags,
            "prerequisites": [],
            "prerequisite_basis": None,
            "_cell": (r["page"], r["col"], r["row"]),
        }
        if r.get("shared_statement_with"):
            obj["shared_statement_with"] = r["shared_statement_with"]
        objectives.append(obj)

    def sort_key(o: dict[str, Any]) -> tuple[Any, ...]:
        tail = o["id"].split("-")[-1]
        num = int(re.sub(r"\D", "", tail) or 0) if not tail.startswith("ADD") else 900
        return (o["unit"], num, o["id"])

    objectives.sort(key=sort_key)
    by_id = {o["id"]: o for o in objectives}
    unit_list = []
    for ukey in sorted(units, key=lambda k: (len(k.split("-")[-1]), k)):
        u = units[ukey]
        u["objectives"] = [o["id"] for o in objectives if o["unit"] == ukey]
        u["lessons"] = [
            {
                "id": f"{ukey}-L{i:02d}",
                "title": lesson_title(by_id[oid]["statement"], by_id[oid]["code"]),
                "objectives": [oid],
                "optional": by_id[oid]["advanced"],
                "status": "not_started",
            }
            for i, oid in enumerate(u["objectives"], start=1)
        ]
        u["assessment_requirements"] = taleem_assessment(grade, key)
        u["mastery_outcomes"] = {
            "criterion": "taleem-mastery-4-of-last-5 (Taleem policy, not an NCP rule)",
            "required_objectives": [o for o in u["objectives"] if not by_id[o]["advanced"]],
            "optional_objectives": [o for o in u["objectives"] if by_id[o]["advanced"]],
        }
        unit_list.append(u)
    subject = {
        "key": key,
        "title": SUBJECT_TITLES[key],
        "status": "sourced",
        "source_ids": [doc["source"]]
        + (["ncc-cs-af"] if key == "computer" and grade >= 9 else []),
        "source_required": None,
        "units": unit_list,
        "review_requirements": list(REVIEW_BASE),
    }
    return subject, objectives


def build_source_required(key: str, grade: int) -> dict[str, Any]:
    sr = dict(SOURCE_REQUIRED[key])
    sr["grade"] = f"G{grade}"
    reviews = list(REVIEW_BASE)
    if key in ("islamiat_ethics", "nazra_quran_ethics", "quran_translation_ethics"):
        reviews.append("scholar")
    return {
        "key": key,
        "title": SUBJECT_TITLES[key],
        "status": "source_required",
        "source_ids": [],
        "source_required": sr,
        "units": [],
        "review_requirements": reviews,
    }


def link_prerequisites(all_objs: dict[str, list[dict[str, Any]]]) -> None:
    """Same progression-grid cell row, nearest earlier grade (same source document)."""
    index: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for objs in all_objs.values():
        for o in objs:
            if "_cell" in o and o["_cell"][1] is not None:
                page, _col, row = o["_cell"]
                index[(o["source_id"], page, row)].append(o)
    for objs in all_objs.values():
        for o in objs:
            if "_cell" not in o or o["_cell"][1] is None:
                continue
            page, _col, row = o["_cell"]
            g = int(o["code"].split("-")[1])
            earlier = [
                x
                for x in index[(o["source_id"], page, row)]
                if int(x["code"].split("-")[1]) < g and x["subject_key"] == o["subject_key"]
            ]
            if not earlier:
                continue
            best = max(int(x["code"].split("-")[1]) for x in earlier)
            o["prerequisites"] = sorted(
                x["id"] for x in earlier if int(x["code"].split("-")[1]) == best
            )
            o["prerequisite_basis"] = (
                "progression-grid-row: same row of the official grid, nearest earlier grade "
                "(layout-derived, unverified)"
            )


def build_early_years(raw: Path) -> dict[str, dict[str, Any]]:
    sg = json.loads((raw / "ext2" / "ece_sg.json").read_text())
    pg = {x["code"]: x for x in json.loads((raw / "ext2" / "ece.json").read_text())}
    garbled = re.compile(r"[µ¶]|\b[0-9A-Z]{5,}\b")
    spines: dict[str, dict[str, Any]] = {}
    for gkey, age, field, label in (
        ("ECE", "3-4", "age_3_4", "Early Childhood Education (approximate age 3-4)"),
        ("KG", "4-5", "age_4_5", "Kindergarten / pre-primary (approximate age 4-5)"),
    ):
        subjects: dict[str, dict[str, Any]] = {}
        objectives: list[dict[str, Any]] = []
        for x in sg:
            code = x["code"]
            letter = code.split("-")[2][0]
            strand_code = code.split("-")[2]
            text = x[field] or ""
            source_id, page, via = "ncp-ece-sg", x["page"], "pdf-table"
            if garbled.search(text) and not text.startswith("Muslim children"):
                alt = pg.get(code, {}).get(field, "")
                if alt and not garbled.search(alt):
                    text, source_id, page, via = alt, "ncp-ece-pg", pg[code]["page"], "apple-vision-ocr"
                else:
                    text = ""
            text = clean(text)
            if not text:
                continue  # this age column is blank for this outcome in the source
            oid = f"{code}:{age}y"
            skey = ECE_SUBJECT_KEYS[letter]
            dom_title = x["domain"].split(":", 1)[1].strip()
            subj = subjects.setdefault(
                skey,
                {
                    "key": skey,
                    "title": dom_title,
                    "status": "sourced",
                    "source_ids": ["ncp-ece-sg", "ncp-ece-pg"],
                    "source_required": None,
                    "pack_subjects": ECE_PACK_SUBJECTS[skey],
                    "units": {},
                    "review_requirements": list(REVIEW_BASE)
                    + ["early_years_specialist", "guardian_usability"],
                },
            )
            ukey = f"{gkey}-{strand_code}"
            strand_title = x["strand"].split(":", 1)[1].strip() if ":" in x["strand"] else x["strand"]
            unit = subj["units"].setdefault(
                ukey,
                {
                    "key": ukey,
                    "source_ref": f"Domain {letter}, Strand {x['strand'].split(':')[0]}",
                    "title": strand_title,
                    "objectives": [],
                },
            )
            unit["objectives"].append(oid)
            statement, truncated = quote(text)
            flags = quality_flags(text, [page])
            objectives.append(
                {
                    "id": oid,
                    "code": code,
                    "subject_key": skey,
                    "unit": ukey,
                    "statement": statement,
                    "statement_form": "quotation",
                    "statement_truncated": truncated,
                    "advanced": False,
                    "age_band": f"{age} years",
                    "same_for_both_ages": bool(x["merged"]),
                    "source_id": source_id,
                    "source_page": page,
                    "source_pages": [page],
                    "text_source": via,
                    "text_verified": False,
                    "extraction_flags": flags,
                    "prerequisites": [f"{code}:3-4y"] if gkey == "KG" and x["age_3_4"] else [],
                    "prerequisite_basis": (
                        "continuum-of-learning: the official ECE grid places the 3-4 and 4-5 "
                        "outcomes of one code side by side"
                        if gkey == "KG" and x["age_3_4"]
                        else None
                    ),
                }
            )
        by_id = {o["id"]: o for o in objectives}
        subj_list = []
        for skey, subj in subjects.items():
            ulist = []
            for ukey, u in subj["units"].items():
                letter = ukey.split("-")[1][0]
                fmt = ECE_FORMATS[letter]
                u["lessons"] = [
                    {
                        "id": f"{ukey}-E{i:02d}",
                        "title": f"{fmt['format'].split(' (')[0].capitalize()}: "
                        f"{lesson_title(by_id[oid]['statement'], by_id[oid]['code'])}",
                        "objectives": [oid],
                        "optional": False,
                        "status": "not_started",
                        "kind": "learning-experience",
                        "format": fmt["format"],
                        "modality": fmt["modality"],
                        "session": "short (about 5-15 minutes), adult-supported",
                        "written_test": False,
                    }
                    for i, oid in enumerate(u["objectives"], start=1)
                ]
                u["assessment_requirements"] = [
                    {
                        "kind": "observation",
                        "basis": "source",
                        "source_id": "sos-2025",
                        "rule": "No written tests. Progress is reported as exceeding, meeting or "
                        "approaching expectations (Scheme of Studies 2025, ECE note, p.17).",
                    },
                    {
                        "kind": "expected-not-forced",
                        "basis": "source",
                        "source_id": "ncp-ece-pg",
                        "rule": "Outcomes are 'expected learning outcomes' for the end of the year; "
                        "children should not be forced beyond their capacity (ECE grid, p.6).",
                    },
                    {
                        "kind": "caregiver-observation",
                        "basis": "taleem-policy",
                        "rule": "A caregiver or mentor records a short observation; the app never "
                        "asks a 3-5-year-old to read or type an answer.",
                    },
                ]
                u["mastery_outcomes"] = {
                    "criterion": "expected-by-end-of-year (observed in play or routine; NCP calls "
                    "these expected learning outcomes, not mastery)",
                    "required_objectives": list(u["objectives"]),
                    "optional_objectives": [],
                }
                extra = []
                if ukey.endswith("E2"):
                    extra.append("safeguarding")
                if ukey.endswith("A3"):
                    extra.append("scholar")
                if extra:
                    u["review_requirements"] = extra
                ulist.append(u)
            subj["units"] = ulist
            subj_list.append(subj)
        spines[gkey] = {
            "grade": gkey,
            "grade_label": label,
            "stage": "ece",
            "subjects": subj_list,
            "objectives": objectives,
            "scheme_of_studies": {
                "source_id": "sos-2025",
                "page": 17,
                "note": "ECE (age 3-5): Literacy (Urdu, English) and Numeracy as core subjects, plus "
                "Health & Physical Education, World Around Us / ICT and Creative Art activities. The "
                "NCP ECE grid has one pre-primary stage with an age continuum (3-4 and 4-5 years); "
                "Taleem maps ECE to the 3-4 column and KG to the 4-5 column. That mapping is a "
                "Taleem decision, not an NCP label.",
            },
        }
    ece_ids = {o["id"] for o in spines["ECE"]["objectives"]}
    for o in spines["KG"]["objectives"]:
        if o["prerequisites"] and not set(o["prerequisites"]) <= ece_ids:
            # the 3-4 cell could not be read cleanly (font-encoding damage), so it was dropped
            o["prerequisites"], o["prerequisite_basis"] = [], None
            o["extraction_flags"].append("age_3_4_counterpart_not_extracted")
    return spines


def finish(spine: dict[str, Any]) -> dict[str, Any]:
    objs = spine["objectives"]
    for o in objs:
        o.pop("_cell", None)
    lessons = [ls for s in spine["subjects"] for u in s["units"] for ls in u["lessons"]]
    head = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "generated_by": GENERATOR,
        "notice": NOTICE,
        "system": "PK-NCP",
        "curriculum_edition": "National Curriculum of Pakistan 2022-23",
        "accessed": ACCESSED,
    }
    counts = {
        "subjects": len(spine["subjects"]),
        "subjects_sourced": sum(s["status"] == "sourced" for s in spine["subjects"]),
        "subjects_source_required": sum(
            s["status"] == "source_required" for s in spine["subjects"]
        ),
        "units": sum(len(s["units"]) for s in spine["subjects"]),
        "objectives": len(objs),
        "lessons": len(lessons),
    }
    return {**head, **spine, "counts": counts}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--pack", type=Path, required=True)
    args = ap.parse_args()
    pack = load_pack(args.pack)
    anomalies: list[str] = []
    coded: dict[str, list[dict[str, Any]]] = {}
    for key in DOCS:
        rows, an = load_coded(args.raw, key)
        coded[key] = rows
        anomalies += an
    cs_af = load_cs_af(args.raw)
    spines: dict[str, dict[str, Any]] = build_early_years(args.raw)
    all_objs: dict[str, list[dict[str, Any]]] = {}
    for grade in range(1, 13):
        subjects = []
        objectives: list[dict[str, Any]] = []
        for key in roster_for(pack, grade):
            if key in SOURCE_REQUIRED and not (key == "science" and grade < 9):
                subjects.append(build_source_required(key, grade))
                continue
            subj, objs = build_coded_subject(grade, key, coded[key], cs_af)
            if not objs:
                anomalies.append(f"G{grade} {key}: no SLOs found in the source for this grade")
            subjects.append(subj)
            objectives += objs
        gkey = f"G{grade}"
        all_objs[gkey] = objectives
        stage = pack[f"G{grade}"]["stage"]
        spines[gkey] = {
            "grade": gkey,
            "grade_label": f"Grade {grade}",
            "stage": stage,
            "subjects": subjects,
            "objectives": objectives,
            "scheme_of_studies": {
                "source_id": "sos-2025",
                "page": SOS_PAGES[grade],
                "note": SOS_NOTES.get(
                    grade, "Compulsory subjects as listed in the Scheme of Studies 2025."
                ),
            },
        }
        if grade == 4:
            spines[gkey]["related_spines"] = [
                {
                    "path": "curriculum/grade-4/spine.json",
                    "relation": "Taleem-authored Grade 4 objectives (139, each with an unreviewed "
                    "AI draft). They are not coded to NCP SLOs; mapping them to the M-04/E-04/S-04/"
                    "SS-04 codes here is an open review task.",
                }
            ]
    link_prerequisites(all_objs)
    args.out.mkdir(parents=True, exist_ok=True)
    for gkey, spine in spines.items():
        d = args.out / gkey
        d.mkdir(exist_ok=True)
        (d / "spine.json").write_text(
            json.dumps(finish(spine), ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    reg = {
        "schema": "taleem.curriculum-sources",
        "accessed": ACCESSED,
        "sources": list(SOURCES.values()),
        "extraction_anomalies": sorted(set(anomalies)),
    }
    (args.out / "ncp" / "sources.json").write_text(
        json.dumps(reg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    for gkey, spine in spines.items():
        c = finish(spine)["counts"]
        print(gkey, c)
    print("anomalies:", len(set(anomalies)))


if __name__ == "__main__":
    main()
