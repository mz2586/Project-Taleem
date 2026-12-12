"""E2E fixture: one complete, SYNTHETIC Curriculum Studio draft for the author -> review spec.

Why this exists: the Studio UI and API can create a draft (title, grade, subject, outcomes) and
edit its localized prose, but nothing a person can reach adds visuals, activities or practice
questions, so a draft created through the UI can never pass automated validation and be submitted.
The browser spec still creates a draft through the UI (and asserts the honest "validation failing"
state); this helper puts one *already complete* draft in the Studio so the submit -> review half of
the workflow can be driven through the real UI.

The draft is built exactly as the demo-cohort seeder builds its lessons (the ingest's merged Grade 4
content, relabelled as an unreviewed demo draft), then renamed and stored as a DRAFT through the
real Studio service. Nothing is published. Test infrastructure only: lives under apps/web/e2e and
never runs outside the e2e harness.

    TALEEM_DATABASE_URL=sqlite:///... python seed_studio_draft.py
"""

from __future__ import annotations

import copy
import os
import sys

from taleem_core.contexts.curriculum_studio.domain.content import Locale, LocalizedText
from taleem_core.tools import demo_cohort as ds

LESSON_ID = os.environ.get("E2E_STUDIO_DRAFT_ID", "E2E-SYNTHETIC-STUDIO-REVIEW-01")
OBJECTIVE = "MATH-G4-NB-01"


def main() -> int:
    url = os.environ.get("TALEEM_DATABASE_URL", "").strip()
    if not url.startswith("sqlite"):
        print("seed_studio_draft: refusing; TALEEM_DATABASE_URL must be the e2e SQLite file")
        return 1
    # Test fixture: reuses the demo seeder's composition (a private helper) on purpose.
    stack = ds._stack_for(url, os.environ, None)
    try:
        with stack.studio() as studio:
            if studio.find(LESSON_ID) is not None:
                print(f"seed_studio_draft: {LESSON_ID} already present")
                return 0
        _, merged = ds.merged_lessons((OBJECTIVE,))
        lesson = copy.deepcopy(ds.demo_lesson(merged[OBJECTIVE], OBJECTIVE))
        lesson.lesson_id = LESSON_ID
        lesson.title = LocalizedText(
            text={
                Locale.UR: "[E2E مصنوعی] جائزے کے لیے سبق",
                Locale.EN: "[E2E synthetic] Lesson for review",
            },
            audio_ref=dict(lesson.title.audio_ref),
        )
        with stack.studio() as studio:
            if studio.placement_errors(lesson):
                lesson.metadata.chapter_key = ""
                lesson.metadata.topic_key = ""
            studio.create(lesson)
        print(f"seed_studio_draft: created draft {LESSON_ID}")
        return 0
    finally:
        stack.dispose()


if __name__ == "__main__":
    sys.exit(main())
