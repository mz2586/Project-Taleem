"""Contact details a child types into homework never reach storage (data minimisation).

The pure detector (``platform/contact_details.py``) and its use on both homework submit routes:
the stored and returned text has the detail replaced, the response names only the kinds removed,
ordinary answers (place value, fractions, money, times) are untouched, and the disclosure screen
still reads what the child actually typed.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from taleem_core.contexts.school.adapters.persistence.models import SubmissionRow
from taleem_core.platform.contact_details import PLACEHOLDER, remove_contact_details
from tests.sealed import plain
from tests.test_self_paced_homework import S, _concerns, _submit, s  # noqa: F401 - fixture


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ("call me on 0300-1234567", ("phone",)),
        ("my number is 03001234567", ("phone",)),
        ("+92 300 1234567", ("phone",)),
        ("0092 42 35761234", ("phone",)),
        ("042 3576 1234", ("phone",)),
        ("۰۳۰۰۱۲۳۴۵۶۷ پر فون کریں", ("phone",)),
        ("write to ali.khan@example.pk", ("email",)),
        ("I live at House 12", ("address",)),
        ("house no. 4B, street 7", ("address",)),
        ("ہمارا مکان نمبر ۱۲ ہے", ("address",)),
        ("گلی نمبر 5 میں", ("address",)),
        ("House 12, 0300 1234567, a@b.co", ("address", "email", "phone")),
    ],
)
def test_contact_details_are_replaced(text: str, kinds: tuple[str, ...]) -> None:
    out = remove_contact_details(text)
    assert out.removed == kinds and out.changed
    assert PLACEHOLDER in out.text
    for digit_run in ("1234567", "۱۲۳۴۵۶۷", "@"):
        assert digit_run not in out.text


@pytest.mark.parametrize(
    "text",
    [
        "1,000,000 is one million",
        "123456789 is the biggest number I wrote",
        "3/4 + 1/4 = 1",
        "Rs. 2500 for 4.5 kg at 10:30",
        "From Ali, with thanks for the food",
        "۱۲۳۴ + ۵۶۷۸ = ۶۹۱۲",
        "The house had 3 rooms and a big street outside",
        "1st 2nd 3rd",
        "",
    ],
)
def test_ordinary_answers_are_untouched(text: str) -> None:
    out = remove_contact_details(text)
    assert out.text == text and out.removed == () and not out.changed


def test_a_phone_number_is_not_stored_or_returned(s: S) -> None:  # noqa: F811
    r = _submit(s, "hw-short", "Thank you Ammi! From Sara, 0300-1234567")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["contact_details_removed"] == ["phone"]
    assert body["submission"]["text"] == f"Thank you Ammi! From Sara, {PLACEHOLDER}"
    assert "1234567" not in json.dumps(body)
    with s.app.state.school_session_factory() as session:
        (row,) = session.scalars(select(SubmissionRow))
        assert "1234567" not in row.text
    text = plain(s.app, row, "text")
    assert "1234567" not in text and PLACEHOLDER in text


def test_a_resubmission_is_cleaned_too(s: S) -> None:  # noqa: F811
    assert _submit(s, "hw-short", "first try").json()["contact_details_removed"] == []
    body = _submit(s, "hw-short", "email me: me@example.com").json()
    assert body["contact_details_removed"] == ["email"]
    assert "example.com" not in body["submission"]["text"]


def test_the_disclosure_screen_still_reads_what_the_child_typed(s: S) -> None:  # noqa: F811
    # A disclosure that also carries a phone number still raises its concern.
    text = "My uncle hits me. Call 0300-1234567"
    body = _submit(s, "hw-long", text).json()
    assert body["contact_details_removed"] == ["phone"]
    (concern,) = _concerns(s.app)
    assert concern.category == "felt_unsafe"
    assert concern.context_submission_id == body["submission"]["submission_id"]
