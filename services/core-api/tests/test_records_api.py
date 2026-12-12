"""Academic records end to end on the composed app (ACADEMIC_RECORDS_CONTRACT).

Covers: the authorization matrix (learner self, own guardian with live consent, a teacher of the
learner's class read-only, everyone else denied, never cross-family), report cards issued by the
reporting context for a pack-calendar period and signed here (one implementation), transcripts
(issue, supersede, cite signed cards), public verification (valid / invalid only), tampering
detected, grade completion against the pack roster, the signing-unavailable refusal, the kill
switch and privacy export / erasure.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update

from taleem_core.contexts.privacy.domain.policy import RetainedSet
from taleem_core.contexts.records.adapters.persistence.models import AcademicDocumentRow
from taleem_core.contexts.records.domain.academic import Calendar
from taleem_core.contexts.reporting.adapters.persistence.models import ReportCardRow
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from taleem_core.platform.kill_switch import is_child_facing
from tests.test_progression_api import (
    OBJ_A,
    OBJ_B,
    OBJ_C,
    UNIT_FR,
    UNIT_MS,
    Clock,
    make_lesson,
    publish,
    store_hierarchy,
)
from tests.test_progression_api import P as ProgressionWorld
from tests.test_progression_api import _finish as finish_check
from tests.test_progression_api import _practise as practise
from tests.test_progression_api import _sit as sit
from tests.test_progression_api import _start as start_check
from tests.test_school_api import _SECRET, Family, _class, _family, _h, _join, _org, _teacher
from tests.test_school_api import _token as token

NOT_ACCREDITED_EN = "Taleem internal record — not an accredited qualification"


@dataclass
class W:
    client: TestClient
    app: FastAPI
    fam: Family
    other: Family
    clock: Clock

    def world(self) -> ProgressionWorld:
        return ProgressionWorld(self.client, self.app, self.fam, self.other, self.clock)


@pytest.fixture
def w() -> W:
    app = create_app(Settings(database_url="", kdf_iterations=1_000, jwt_dev_secret=_SECRET))
    store_hierarchy(app)
    publish(app, make_lesson("L-A", OBJ_A, "u-fractions", "t1"))
    publish(app, make_lesson("L-B", OBJ_B, "u-fractions", "t2"))
    publish(app, make_lesson("L-C", OBJ_C, "u-measure", "t1"))
    client = TestClient(app)
    fam = _family(client, "records@example.com")
    other = _family(client, "other-records@example.com")
    clock = Clock()
    app.state.progression_service._now = clock
    return W(client, app, fam, other, clock)


def _learner(w: W, fam: Family | None = None) -> str:
    return f"/v1/records/learners/{(fam or w.fam).student_ref}"


def _child(w: W, fam: Family | None = None) -> str:
    return f"/v1/records/children/{(fam or w.fam).student_ref}"


def _closed_year() -> str:
    """The previous academic year of the PK-NCP calendar (April start): always closed."""
    return Calendar().year_of(time.time() - 370 * 86400)


def _issue_card(w: W) -> dict[str, Any]:
    res = w.client.post(
        _child(w) + "/report-cards",
        json={"period_key": "year", "academic_year": _closed_year()},
        headers=w.fam.guardian,
    )
    assert res.status_code == 201, res.text
    return dict(res.json())


def _issue_transcript(w: W, headers: dict[str, str] | None = None, base: str = "") -> Any:
    return w.client.post((base or _child(w)) + "/transcripts", headers=headers or w.fam.guardian)


def _verify(w: W, document_id: str, content_hash: str) -> dict[str, Any]:
    res = w.client.post(
        "/v1/records/verify", json={"document_id": document_id, "content_hash": content_hash}
    )
    assert res.status_code == 200, res.text
    return dict(res.json())


# ------------------------------------------------------------------------ authorization


def test_authorization_matrix_is_deny_by_default_and_never_cross_family(w: W) -> None:
    c = w.client
    # The learner: themself only (another learner's ref is a 403, the IDOR guard).
    assert c.get(_learner(w), headers=w.fam.learner).status_code == 200
    assert c.get(_learner(w, w.other), headers=w.fam.learner).status_code == 403
    assert c.get(_learner(w), headers=w.other.learner).status_code == 403
    # The guardian: their own child only; another family's child is a 404.
    assert c.get(_child(w), headers=w.fam.guardian).status_code == 200
    assert c.get(_child(w), headers=w.other.guardian).status_code == 404
    assert c.get(_child(w, w.other), headers=w.fam.guardian).status_code == 404
    assert _issue_transcript(w, w.other.guardian).status_code == 404
    # One route family per role.
    assert c.get(_learner(w), headers=w.fam.guardian).status_code == 404
    assert c.get(_child(w), headers=w.fam.learner).status_code == 404
    # A teacher: read only, only a learner in their own class.
    org = _org(c, "Records School")
    teacher = _teacher(c, org, "t@records.example")
    stranger = _teacher(c, org, "s@records.example")
    klass = _class(c, teacher, "Grade 4 Gold")
    assert c.get(_learner(w), headers=teacher).status_code == 404
    assert _join(c, w.fam, klass["join_code"]) == 200
    assert c.get(_learner(w), headers=teacher).status_code == 200
    assert c.get(_learner(w) + "/documents", headers=teacher).status_code == 200
    assert c.get(_learner(w), headers=stranger).status_code == 404
    assert c.get(_learner(w, w.other), headers=teacher).status_code == 404
    assert _issue_transcript(w, teacher, _learner(w)).status_code == 403
    assert c.get(_child(w), headers=teacher).status_code == 404
    # Everyone else: denied by the PDP; no token: 401.
    for role in ("mentor", "system", "subject_author", "safeguarding_lead"):
        h = _h(token(role, "x"))
        assert c.get(_learner(w), headers=h).status_code == 403, role
        assert c.get(_child(w), headers=h).status_code == 403, role
    assert c.get(_child(w)).status_code == 401


def test_withdrawn_consent_pauses_records_for_guardian_and_learner(w: W) -> None:
    withdrawn = w.client.post(
        "/v1/identity/consents:withdraw",
        json={"studentRef": w.fam.student_ref},
        headers=w.fam.guardian,
    )
    assert withdrawn.status_code == 200
    res = w.client.get(_child(w), headers=w.fam.guardian)
    assert res.status_code == 403 and res.json()["code"] == "CONSENT_REQUIRED"
    assert _issue_transcript(w).status_code == 403
    assert w.client.get(_learner(w), headers=w.fam.learner).status_code == 403


# ------------------------------------------------------------------------- report cards


def test_a_report_card_is_reportings_card_signed_here_and_verifiable(w: W) -> None:
    signed = _issue_card(w)
    card_id = signed["document_id"]
    assert card_id.startswith("rpc_") and signed["kind"] == "report_card"
    assert signed["verified"] is True and signed["accredited"] is False
    assert signed["notice"]["en"] == NOT_ACCREDITED_EN
    assert signed["signature"]["development_key"] is True
    assert signed["card_href"] == f"/v1/reporting/report-cards/{card_id}"
    # The card is the reporting context's own: one implementation, same id and hash.
    listed = w.client.get(
        f"/v1/reporting/children/{w.fam.student_ref}/report-cards", headers=w.fam.guardian
    ).json()["report_cards"]
    (card,) = listed
    assert card["card_id"] == card_id and card["content_hash"] == signed["content_hash"]
    assert card["issued_by"] == "system"
    # Asking again returns the same signed card; nothing new is issued.
    again = _issue_card(w)
    assert again["document_id"] == card_id and again["signature"] == signed["signature"]
    # Public verification: valid / invalid only.
    ok = _verify(w, card_id, signed["content_hash"])
    assert ok["valid"] is True and ok["kind"] == "report_card" and ok["superseded"] is False
    assert set(ok) <= {
        "valid",
        "checked_at",
        "notice",
        "accredited",
        "kind",
        "issued_at",
        "superseded",
        "signing_kid",
        "development_key",
    }
    text = json.dumps(ok)
    assert w.fam.student_ref not in text and "Zara" not in text
    for bad_id, bad_hash in (
        (card_id, "0" * 64),
        ("rpc_unknown", signed["content_hash"]),
        ("acr_unknown", signed["content_hash"]),
        ("x" * 64, signed["content_hash"]),
    ):
        answer = _verify(w, bad_id, bad_hash)
        assert answer["valid"] is False and set(answer) == {
            "valid",
            "checked_at",
            "notice",
            "accredited",
        }


def test_report_cards_only_for_closed_calendar_periods(w: W) -> None:
    current = Calendar().year_of(time.time())
    open_year = w.client.post(
        _child(w) + "/report-cards",
        json={"period_key": "year", "academic_year": current},
        headers=w.fam.guardian,
    )
    assert open_year.status_code == 422 and open_year.json()["code"] == "PERIOD_NOT_CLOSED"
    bad = w.client.post(
        _child(w) + "/report-cards",
        json={"period_key": "term-9", "academic_year": current},
        headers=w.fam.guardian,
    )
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_PERIOD"
    year = w.client.post(
        _child(w) + "/report-cards",
        json={"period_key": "year", "academic_year": "2026"},
        headers=w.fam.guardian,
    )
    assert year.status_code == 422 and year.json()["code"] == "INVALID_ACADEMIC_YEAR"


# --------------------------------------------------------------------------- transcripts


def test_transcripts_are_immutable_supersede_and_cite_signed_cards(w: W) -> None:
    card = _issue_card(w)
    first = _issue_transcript(w)
    assert first.status_code == 201, first.text
    t1 = first.json()
    assert t1["document_id"].startswith("acr_") and t1["verified"] is True
    body = t1["body"]
    assert body["kind"] == "transcript" and body["accredited"] is False
    assert body["notice"]["en"] == NOT_ACCREDITED_EN
    (g4,) = body["grades"]
    assert g4["grade_key"] == "G4" and g4["current"] is True
    assert g4["report_cards"][0]["card_id"] == card["document_id"]
    assert g4["report_cards"][0]["content_hash"] == card["content_hash"]
    assert t1["body_canonical"] and json.loads(t1["body_canonical"]) == body
    # A learner may ask for one too; it supersedes the guardian's (nothing is edited).
    second = _issue_transcript(w, w.fam.learner, _learner(w))
    assert second.status_code == 201, second.text
    t2 = second.json()
    assert t2["body"]["supersedes"] == t1["document_id"]
    docs = {
        d["document_id"]: d
        for d in w.client.get(_child(w) + "/documents", headers=w.fam.guardian).json()["documents"]
    }
    assert docs[t1["document_id"]]["status"] == "superseded"
    assert docs[t1["document_id"]]["superseded_by"] == t2["document_id"]
    assert docs[t2["document_id"]]["status"] == "current"
    assert docs[card["document_id"]]["kind"] == "report_card"
    assert "body" not in docs[t1["document_id"]]
    # The old transcript still verifies, and says it was superseded.
    old = _verify(w, t1["document_id"], t1["content_hash"])
    assert old["valid"] is True and old["superseded"] is True and old["kind"] == "transcript"
    assert _verify(w, t2["document_id"], t2["content_hash"])["superseded"] is False
    # Reading one document: own family only.
    url = _child(w) + f"/documents/{t1['document_id']}"
    assert w.client.get(url, headers=w.fam.guardian).json()["body"] == body
    assert w.client.get(url, headers=w.other.guardian).status_code == 404
    other_url = _child(w, w.other) + f"/documents/{t1['document_id']}"
    assert w.client.get(other_url, headers=w.other.guardian).status_code == 404


def test_tampering_with_stored_records_is_detected(w: W) -> None:
    card = _issue_card(w)
    t = _issue_transcript(w).json()
    with w.app.state.records_session_factory() as s, s.begin():
        forged = t["body_canonical"].replace('"accredited":false', '"accredited":true', 1)
        s.execute(
            update(AcademicDocumentRow)
            .where(AcademicDocumentRow.document_id == t["document_id"])
            .values(body=forged)
        )
    assert _verify(w, t["document_id"], t["content_hash"])["valid"] is False
    view = w.client.get(_child(w) + f"/documents/{t['document_id']}", headers=w.fam.guardian)
    assert view.json()["verified"] is False
    # Editing the reporting card after it was signed breaks the signature check too.
    assert _verify(w, card["document_id"], card["content_hash"])["valid"] is True
    with w.app.state.reporting_session_factory() as s, s.begin():
        row = s.get(ReportCardRow, card["document_id"])
        assert row is not None
        row.body = row.body.replace('"has_evidence"', '"has_evidence_x"', 1)
    assert _verify(w, card["document_id"], card["content_hash"])["valid"] is False


def test_signing_unavailable_refuses_to_issue(w: W) -> None:
    w.app.state.records_service._signer = None
    res = _issue_transcript(w)
    assert res.status_code == 503 and res.json()["code"] == "RECORDS_SIGNING_UNAVAILABLE"
    overview = w.client.get(_child(w), headers=w.fam.guardian).json()
    assert overview["signing_available"] is False


def test_public_keys_are_published(w: W) -> None:
    jwks = w.client.get("/v1/records/signing-keys").json()
    (key,) = jwks["keys"]
    assert key["kid"] == "dev-records-ed25519-1" and key["alg"] == "EdDSA"
    assert set(key) == {"kty", "crv", "kid", "use", "alg", "x"}


# ------------------------------------------------------------------ grade completion


def test_grade_completion_is_measured_against_the_pack_roster(w: W) -> None:
    """Every published G4 unit passed: the path says the grade is completed, but the PK-NCP
    roster requires subjects with no published lessons, so the record says in progress."""
    pw = w.world()
    for code in (OBJ_A, OBJ_B, OBJ_C):
        practise(pw, code)
    for unit in (UNIT_FR, UNIT_MS):
        start = start_check(pw, unit).json()
        sit(pw, start)
        assert finish_check(pw, start["sitting_id"], unit).json()["passed"] is True
    path = w.client.get(
        f"/v1/learning/students/{w.fam.student_ref}/path", headers=w.fam.learner
    ).json()
    assert path["grade_state"] == "completed"
    overview = w.client.get(_child(w), headers=w.fam.guardian).json()
    assert overview["notice"]["en"] == NOT_ACCREDITED_EN and overview["issued"] is False
    (g4,) = [g for g in overview["grades"] if g["grade_key"] == "G4"]
    completion = g4["completion"]
    assert completion["requirements_source"] == "pack_roster"
    assert completion["status"] == "in_progress" and completion["label"] is None
    assert "urdu" in completion["content_unavailable"]
    math = next(s for s in g4["subjects"] if s["subject_key"] == "math")
    assert math["status"] == "completed" and math["units_completed"] == 2
    assert [p["key"] for p in overview["periods"]] == ["term-1", "term-2", "year"]


# ------------------------------------------------------------------ kill switch, privacy


def test_kill_switch_covers_learner_routes_not_guardian_or_verify() -> None:
    assert is_child_facing("/v1/records/learners/stu_1/transcripts")
    assert not is_child_facing("/v1/records/children/stu_1")
    assert not is_child_facing("/v1/records/verify")


def test_privacy_export_and_erasure_cover_records(w: W) -> None:
    card = _issue_card(w)
    t = _issue_transcript(w).json()
    privacy = w.app.state.privacy_service
    store = next(s for s in privacy._stores if s.name == "records")
    assert set(store.covers()) == {
        "records.academic_document",
        "records.report_card_signature",
    }
    exported = store.export(w.fam.student_ref)
    (doc,) = exported["academic_documents"]
    assert doc["document_id"] == t["document_id"] and doc["hash_verified"] is True
    (sig,) = exported["report_card_signatures"]
    assert sig["card_id"] == card["document_id"]
    erased = store.erase(w.fam.student_ref, RetainedSet())
    assert erased == {"academic_document": 1, "report_card_signature": 1}
    assert store.remaining(w.fam.student_ref) == {
        "academic_document": 0,
        "report_card_signature": 0,
    }
    assert _verify(w, t["document_id"], t["content_hash"])["valid"] is False
    assert _verify(w, card["document_id"], card["content_hash"])["valid"] is False
