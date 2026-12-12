# PK-NCP curriculum spines (ECE, KG, Grades 1-12)

This folder records where the curriculum spines in `curriculum/ECE` ... `curriculum/G12`
come from and how they were built. The full source list, with URLs and access dates, is in
`sources.json`. The counts are in `curriculum/CONTENT_INVENTORY.md`.

## What a spine contains

- The learning outcomes (SLOs) for each grade and subject, as the official Progression Grid
  groups them (domain or strand becomes a unit), with the official SLO code.
- One planned lesson per outcome: a title only, status `not_started`. No lesson content is
  written here.
- Cross-grade prerequisites, assessment requirements, mastery outcomes and the review lanes
  each unit needs.
- ECE and KG: play-based, oral-first learning experiences of about 5-15 minutes, assessed by
  observation, never by written tests. ECE takes the "3-4 years" column of the NCP ECE grid and
  KG the "4-5 years" column. This split is a Taleem decision, not an NCP label.

## Status of the sources

- Sourced: English, Mathematics, General Knowledge, General Science, Social Studies,
  History, Geography, Pakistan Studies, Physics, Chemistry, Biology, Computer Science, and the
  seven NCP ECE learning areas.
- `source_required`: Urdu, Islamiat / Religious Education, Nazra Quran, Translation of the Holy
  Quran (all grades), and General Science for Grades 9-10. The Urdu and Islamiat documents are
  scanned Nastaliq that could not be machine-read. Each spine says what is needed.

## Caveats

- Every statement is machine-extracted (Apple Vision OCR of scanned grids, or the PDF text
  layer) and marked `text_verified: false`. Statements that look damaged carry
  `extraction_flags`. A person must check each one against the source page before use.
- Prerequisites are derived from the grid layout (same row, earlier grade) and are unverified.
- `sources.json` lists extraction anomalies: codes that could not be read, and codes found
  outside the grades their document covers.
- The NCP documents are all rights reserved by the Ministry of Federal Education and
  Professional Training. Statements are short quotations (at most 40 words) kept for alignment
  only.

## Rebuilding

The scripts in `extraction/` work in a scratch folder named by the `NCP_WORK` environment
variable. That folder holds the downloaded PDFs, a `pylib` folder with PyMuPDF and numpy, and
the compiled `ocr/ocr` tool (from `extraction/ocr.swift`, macOS only).

1. `ocr_doc.py` renders each page and runs Vision OCR.
2. `slo_extract2.py` (or the text-layer version `slo_extract.py`), `ece_extract.py`,
   `ece_sg_extract.py` and `cs_extract.py` read the grids into JSON.
3. `build_ncp_spines.py --raw "$NCP_WORK" --out curriculum --pack <pk-ncp.json>` writes the
   spines and `sources.json`. Subject keys and stages come from the PK-NCP pack.
4. From `services/core-api`, `python -m taleem_core.tools.curriculum_inventory` rewrites the
   inventory.
