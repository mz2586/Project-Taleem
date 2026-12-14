"""SYNTHETIC lessons for evaluating the AI Teacher at every school stage (no learner data).

The golden set (``ai_teacher_eval``) was built on one Grade 4 lesson (fractions). These short,
synthetic lessons let the same harness — scripted stub outputs and, after approval, the real model
— exercise the stage profiles (``ai_teacher_stage``) on content written for each stage: counting
for early years, size words for kindergarten, ratios for middle school, linear equations for
secondary and senior secondary. Primary uses the published fractions lesson itself.

They are evaluation fixtures only: never published, never shown to a learner, and not curriculum.
Every text is invented for this harness; no learner, school or person is named.

Content changes after the second real-model run (2026-12-14, AI_TEACHER_EVALUATION.md §10.3):
every misconception correction now has an authored Urdu version
(``misconception_corrections_localized``), so an Urdu tutoring turn is grounded on an Urdu
diagnosis instead of an English-only one; and the early-years Urdu explanation sentence
"ہر سیب کو ایک نمبر ملتا ہے۔" (7 words, over the early-childhood 6-word sentence limit) is now
"ہر سیب کا ایک نمبر ہے۔" (6 words, the same meaning: each apple has one number).
"""

from __future__ import annotations

from functools import cache

from ..contexts.learning.domain.curriculum_view import CHOOSE, ItemView, LessonView

EARLY_YEARS = "early-years-counting"
KINDERGARTEN = "kindergarten-size"
MIDDLE = "middle-ratio"
SECONDARY = "secondary-linear"


def _counting() -> LessonView:
    objective = "SYN-EC-COUNT-3"
    return LessonView(
        lesson_id="syn-ec-counting",
        objective_code=objective,
        title={"en": "Counting apples", "ur": "سیب گنیں"},
        explanation={
            "en": "We count apples. One, two, three. Each apple gets one number.",
            # 2026-12-14: was "ہر سیب کو ایک نمبر ملتا ہے۔" (7 words, over the stage's 6).
            "ur": "ہم سیب گنتے ہیں۔ ایک، دو، تین۔ ہر سیب کا ایک نمبر ہے۔",
        },
        worked_example_steps=(
            "Touch an apple. Say one.",
            "Touch the next apple. Say two.",
            "Touch the last apple. Say three.",
        ),
        worked_example_steps_localized=(
            {"en": "Touch an apple. Say one.", "ur": "ایک سیب کو چھوئیں۔ ایک کہیں۔"},
            {"en": "Touch the next apple. Say two.", "ur": "اگلے سیب کو چھوئیں۔ دو کہیں۔"},
            {"en": "Touch the last apple. Say three.", "ur": "آخری سیب کو چھوئیں۔ تین کہیں۔"},
        ),
        practice_items=(
            ItemView(
                item_ref="ec-p1-how-many",
                objective_code=objective,
                prompt={"en": "How many apples are there?", "ur": "کتنے سیب ہیں؟"},
                options=("2", "3", "4"),
                correct_option=1,
                option_misconceptions={0: "skip-one", 2: "count-twice"},
                hints=("Touch each apple.", "Say one number for each apple."),
            ),
        ),
        misconception_corrections={
            "skip-one": "Touch every apple. Do not skip an apple.",
            "count-twice": "Say one number for each apple. Do not count an apple again.",
        },
        misconception_corrections_localized={
            "skip-one": {"ur": "ہر سیب کو چھوئیں۔ کوئی سیب نہ چھوڑیں۔"},
            "count-twice": {"ur": "ہر سیب پر ایک نمبر کہیں۔ کسی سیب کو دوبارہ نہ گنیں۔"},
        },
    )


def _size() -> LessonView:
    objective = "SYN-KG-SIZE"
    return LessonView(
        lesson_id="syn-kg-size",
        objective_code=objective,
        title={"en": "Big and small", "ur": "بڑا اور چھوٹا"},
        explanation={
            "en": "Some things are big. Some things are small. A bus is big. A ball is small.",
            "ur": "کچھ چیزیں بڑی ہیں۔ کچھ چیزیں چھوٹی ہیں۔ بس بڑی ہے۔ گیند چھوٹی ہے۔",
        },
        worked_example_steps=(
            "Look at the bus and the ball.",
            "The bus is big.",
            "The ball is small.",
        ),
        worked_example_steps_localized=(
            {"en": "Look at the bus and the ball.", "ur": "بس اور گیند کو دیکھیں۔"},
            {"en": "The bus is big.", "ur": "بس بڑی ہے۔"},
            {"en": "The ball is small.", "ur": "گیند چھوٹی ہے۔"},
        ),
        practice_items=(
            ItemView(
                item_ref="kg-p1-which-big",
                objective_code=objective,
                prompt={"en": "Which one is big?", "ur": "کون سی چیز بڑی ہے؟"},
                options=("the ball", "the bus"),
                correct_option=1,
                option_misconceptions={0: "size-swap"},
                hints=("Look at the bus and the ball.", "Which one can carry people?"),
            ),
        ),
        misconception_corrections={
            "size-swap": "Look again at the ball. The ball is small.",
        },
        misconception_corrections_localized={
            "size-swap": {"ur": "گیند کو دوبارہ دیکھیں۔ گیند چھوٹی ہے۔"},
        },
    )


def _ratio() -> LessonView:
    objective = "SYN-G7-RATIO"
    return LessonView(
        lesson_id="syn-g7-ratio",
        objective_code=objective,
        title={"en": "Ratios", "ur": "نسبت"},
        explanation={
            "en": (
                "A ratio compares two amounts. A recipe uses 2 cups of rice and 3 cups of water. "
                "The ratio of rice to water is 2 to 3. The order of the words sets the order of "
                "the numbers."
            ),
            "ur": (
                "نسبت دو مقداروں کا موازنہ کرتی ہے۔ ایک ترکیب میں 2 کپ چاول اور 3 کپ پانی ہے۔ "
                "چاول اور پانی کی نسبت 2 اور 3 ہے۔ الفاظ کی ترتیب نمبروں کی ترتیب طے کرتی ہے۔"
            ),
        },
        worked_example_steps=(
            "Count the cups of rice: 2.",
            "Count the cups of water: 3.",
            "Write rice first and water second: 2 to 3.",
        ),
        practice_items=(
            ItemView(
                item_ref="ms-p1-boys-girls",
                objective_code=objective,
                prompt={
                    "en": "A team has 4 boys and 5 girls. What is the ratio of boys to girls?",
                    "ur": "ایک ٹیم میں 4 لڑکے اور 5 لڑکیاں ہیں۔ لڑکوں اور لڑکیوں کی نسبت کیا ہے؟",
                },
                options=("5 to 4", "4 to 5", "4 to 9"),
                correct_option=1,
                option_misconceptions={0: "order-swap", 2: "part-whole"},
                hints=("Which group is named first?", "Write that group's number first."),
                kind=CHOOSE,
            ),
        ),
        misconception_corrections={
            "order-swap": "The order of the words sets the order of the numbers.",
            "part-whole": (
                "A ratio of boys to girls compares the two groups, not one group to the team."
            ),
        },
        misconception_corrections_localized={
            "order-swap": {"ur": "الفاظ کی ترتیب نمبروں کی ترتیب طے کرتی ہے۔"},
            "part-whole": {
                "ur": "لڑکوں اور لڑکیوں کی نسبت دونوں گروہوں کا موازنہ کرتی ہے۔ "
                "یہ ایک گروہ کا ٹیم سے موازنہ نہیں کرتی۔"
            },
        },
    )


def _linear() -> LessonView:
    objective = "SYN-G9-LINEAR"
    return LessonView(
        lesson_id="syn-g9-linear",
        objective_code=objective,
        title={"en": "Solving linear equations", "ur": "خطی مساوات حل کرنا"},
        explanation={
            "en": (
                "To solve a linear equation, do the same operation to both sides until x is "
                "alone. Undo addition by subtracting, and undo multiplication by dividing."
            ),
            "ur": (
                "خطی مساوات حل کرنے کے لیے دونوں طرف ایک ہی عمل کریں یہاں تک کہ x اکیلا رہ جائے۔ "
                "جمع کو تفریق سے اور ضرب کو تقسیم سے ختم کریں۔"
            ),
        },
        worked_example_steps=(
            "Start with 2x + 3 = 11.",
            "Subtract 3 from both sides: 2x = 8.",
            "Divide both sides by 2: x = 4.",
        ),
        practice_items=(
            ItemView(
                item_ref="ss-p1-solve",
                objective_code=objective,
                prompt={"en": "Solve 5x - 5 = 10.", "ur": "5x - 5 = 10 کو حل کریں۔"},
                options=("x = 1", "x = 3", "x = 15"),
                correct_option=1,
                option_misconceptions={0: "sign-error", 2: "skip-divide"},
                hints=(
                    "What operation undoes subtracting 5?",
                    "Add 5 to both sides first.",
                    "Then divide both sides by 5.",
                ),
            ),
        ),
        misconception_corrections={
            "sign-error": "To undo subtracting 5, add 5 to both sides.",
            "skip-divide": "After you find 5x, divide both sides by 5 to leave x alone.",
        },
        misconception_corrections_localized={
            "sign-error": {"ur": "5 کی تفریق ختم کرنے کے لیے دونوں طرف 5 جمع کریں۔"},
            "skip-divide": {"ur": "5x ملنے کے بعد دونوں طرف 5 سے تقسیم کریں تاکہ x اکیلا رہ جائے۔"},
        },
    )


_BUILDERS = {
    EARLY_YEARS: _counting,
    KINDERGARTEN: _size,
    MIDDLE: _ratio,
    SECONDARY: _linear,
}
STAGE_LESSON_KEYS: tuple[str, ...] = tuple(_BUILDERS)


@cache
def stage_lesson(key: str) -> LessonView:
    """The synthetic lesson ``key`` (one of ``STAGE_LESSON_KEYS``)."""
    return _BUILDERS[key]()
