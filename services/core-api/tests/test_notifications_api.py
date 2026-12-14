"""In-app notifications end to end on the composed app (NOTIFICATIONS_CONTRACT).

Covers: real producers (homework assigned / submitted / marked / returned, report card issued)
create one notification per recipient; each recipient lists and marks read only their own
(another learner 403, another guardian / another class's teacher / a wrong role 404, roles with no
notifications 403); no free text and no safeguarding detail ever reaches a notification, and a
flagged answer never notifies the teacher; the learner copy is minimal; the kill switch and the
learner gate apply to the learner route; mark-read is idempotent; privacy export and erasure;
the delivery channel is the no-op one.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from taleem_core.contexts.notifications.adapters.delivery import NoOpDeliveryChannel
from taleem_core.contexts.notifications.adapters.persistence.models import NotificationRow
from taleem_core.platform.kill_switch import is_child_facing
from taleem_core.ports.domain_events import DomainEvent
from taleem_core.vertical_slice.fractions_lesson import OBJECTIVE_CODE
from tests.test_reporting_api import R, _closed_now, _generate, make_world
from tests.test_school_api import Family, _class, _family, _join, _teacher, _token

FEEDBACK = "TEACHER-FREE-TEXT say why the parts are equal"
CHILD_TEXT = "CHILD-FREE-TEXT Ammi cut the roti into 4 equal parts"
DISCLOSURE = "My uncle hits me when nobody is home."


@dataclass
class N:
    r: R
    assignment: str

    @property
    def client(self) -> TestClient:
        return self.r.client


@pytest.fixture
def n() -> N:
    r = make_world()
    made = r.client.post(
        f"/v1/school/classes/{r.class_a}/assignments",
        json={"objectiveCode": OBJECTIVE_CODE, "dueAt": time.time() + 86400},
        headers=r.teacher_a,
    )
    assert made.status_code == 201, made.text
    return N(r, str(made.json()["assignment_id"]))


def _learner_url(fam: Family) -> str:
    return f"/v1/notifications/learners/{fam.student_ref}"


def _learner(n: N, fam: Family | None = None, headers: Any = None) -> Any:
    f = fam or n.r.fam
    return n.client.get(_learner_url(f), headers=headers or f.learner)


def _guardian(n: N, headers: Any = None, **params: Any) -> Any:
    return n.client.get(
        "/v1/notifications/guardian", params=params, headers=headers or n.r.fam.guardian
    )


def _teacher_list(n: N, headers: Any = None) -> Any:
    return n.client.get("/v1/notifications/teacher", headers=headers or n.r.teacher_a)


def _kinds(res: Any) -> list[str]:
    assert res.status_code == 200, res.text
    return [x["kind"] for x in res.json()["notifications"]]


def _submit(n: N, item: str, text: str = CHILD_TEXT) -> Any:
    fam = n.r.fam
    return n.client.post(
        f"/v1/school/learners/{fam.student_ref}/homework/{n.assignment}/items/{item}:submit",
        json={"text": text},
        headers=fam.learner,
    )


# --------------------------------------------------------------------------- producers


def test_assigning_homework_notifies_the_learner_and_guardian_not_others(n: N) -> None:
    (mine,) = _learner(n).json()["notifications"]
    assert mine["kind"] == "homework_assigned" and mine["read"] is False
    # The learner's copy is minimal: no student_ref (always themself), no class.
    assert set(mine) == {"id", "kind", "created_at", "read", "params"}
    assert set(mine["params"]) == {"assignment_id", "objective_code", "due_at"}
    assert mine["params"]["objective_code"] == OBJECTIVE_CODE
    (theirs,) = _guardian(n).json()["notifications"]
    assert theirs["kind"] == "homework_assigned"
    assert theirs["student_ref"] == n.r.fam.student_ref
    assert theirs["params"]["class_id"] == n.r.class_a
    assert _guardian(n).json()["unread"] == 1
    # A learner in no class, and their guardian, hear nothing.
    assert _kinds(_learner(n, n.r.loner)) == []
    assert _kinds(_guardian(n, n.r.loner.guardian)) == []
    assert _kinds(_teacher_list(n)) == []


def test_submit_mark_and_return_notify_the_right_people_without_free_text(n: N) -> None:
    sub = _submit(n, "hw-long")
    assert sub.status_code == 200, sub.text
    sub_id = sub.json()["submission"]["submission_id"]
    (to_teacher,) = _teacher_list(n).json()["notifications"]
    assert to_teacher["kind"] == "homework_submitted"
    assert to_teacher["student_ref"] == n.r.fam.student_ref
    assert to_teacher["params"] == {
        "submission_id": sub_id,
        "assignment_id": n.assignment,
        "class_id": n.r.class_a,
        "objective_code": OBJECTIVE_CODE,
    }
    # Another school's teacher hears nothing.
    assert _kinds(_teacher_list(n, n.r.teacher_b)) == []

    back = n.client.post(
        f"/v1/school/submissions/{sub_id}:return",
        json={"feedback": FEEDBACK},
        headers=n.r.teacher_a,
    )
    assert back.status_code == 200, back.text
    assert _submit(n, "hw-long", CHILD_TEXT + " again").status_code == 200
    mark = n.client.post(
        f"/v1/school/submissions/{sub_id}:mark",
        json={"outcome": "met", "score": 3, "feedback": FEEDBACK},
        headers=n.r.teacher_a,
    )
    assert mark.status_code == 200, mark.text

    assert _kinds(_learner(n)) == ["homework_marked", "homework_returned", "homework_assigned"]
    guardian = _guardian(n).json()["notifications"]
    assert [x["kind"] for x in guardian][:2] == ["homework_marked", "homework_returned"]
    assert guardian[0]["params"]["outcome"] == "met"
    # The resubmission is a second answer to mark.
    assert _kinds(_teacher_list(n)) == ["homework_submitted", "homework_submitted"]
    with n.r.app.state.notifications_session_factory() as s:
        stored = json.dumps([dict(r.params) for r in s.scalars(select(NotificationRow))])
    for leaked in (FEEDBACK, "TEACHER-FREE-TEXT", "CHILD-FREE-TEXT", "roti"):
        assert leaked not in stored


def test_a_flagged_answer_never_notifies_anyone(n: N) -> None:
    flagged = _submit(n, "hw-short", DISCLOSURE)
    assert flagged.status_code == 200, flagged.text
    # The disclosure screen raised a concern: the teacher is not told an answer is waiting, and
    # no guardian or learner notification mentions it.
    assert _kinds(_teacher_list(n)) == []
    assert _kinds(_learner(n)) == ["homework_assigned"]
    assert _kinds(_guardian(n)) == ["homework_assigned"]
    with n.r.app.state.notifications_session_factory() as s:
        dump = json.dumps([[r.kind, dict(r.params)] for r in s.scalars(select(NotificationRow))])
    assert "uncle" not in dump and "concern" not in dump and "safeguarding" not in dump


def test_raising_a_safeguarding_concern_creates_no_notification(n: N) -> None:
    before = _count(n)
    raised = n.client.post(
        "/v1/safeguarding/concerns",
        json={"category": "felt_unsafe", "text": DISCLOSURE},
        headers=n.r.fam.learner,
    )
    assert raised.status_code in (201, 202), raised.text
    assert _count(n) == before
    # And the sink refuses any safeguarding event outright, whatever it carries.
    sink = n.r.app.state.notification_events
    sink.emit(
        DomainEvent(
            "safeguarding.concern_raised",
            n.r.fam.student_ref,
            time.time(),
            {"assignment_id": "x", "card_id": "y"},
        )
    )
    assert _count(n) == before


def _count(n: N) -> int:
    with n.r.app.state.notifications_session_factory() as s:
        return int(s.scalar(select(func.count()).select_from(NotificationRow)) or 0)


def test_a_system_report_card_notifies_learner_and_guardian(n: N) -> None:
    made = _generate(n.r, n.r.loner, _closed_now())
    assert made.status_code == 201, made.text
    card = made.json()["card_id"]
    (mine,) = _learner(n, n.r.loner).json()["notifications"]
    assert mine["kind"] == "report_card_issued" and mine["params"] == {"card_id": card}
    (theirs,) = _guardian(n, n.r.loner.guardian).json()["notifications"]
    assert theirs["kind"] == "report_card_issued"
    assert set(theirs["params"]) == {"card_id", "period_start", "period_end"}


# --------------------------------------------------------------------------- authorization


def test_learner_route_is_self_only_and_role_scoped(n: N) -> None:
    c, fam, other = n.client, n.r.fam, n.r.loner
    note = _learner(n).json()["notifications"][0]["id"]
    # Another learner's ref: the IDOR guard (403). Another learner marking mine: 403 too.
    assert c.get(_learner_url(fam), headers=other.learner).status_code == 403
    mark = f"{_learner_url(fam)}/items/{note}:read"
    assert c.post(mark, headers=other.learner).status_code == 403
    # Their own ref but my notification id: as if it did not exist.
    assert c.post(
        f"{_learner_url(other)}/items/{note}:read", headers=other.learner
    ).status_code == (404)
    # A guardian or a teacher on the learner route: 404 (one route family per role).
    assert c.get(_learner_url(fam), headers=fam.guardian).status_code == 404
    assert c.get(_learner_url(fam), headers=n.r.teacher_a).status_code == 404
    # A learner on the adult routes: 404.
    assert c.get("/v1/notifications/guardian", headers=fam.learner).status_code == 404
    assert c.get("/v1/notifications/teacher", headers=fam.learner).status_code == 404
    # No token: 401.
    assert c.get(_learner_url(fam)).status_code == 401


def test_guardian_sees_only_their_own_family(n: N) -> None:
    c, fam, other = n.client, n.r.fam, n.r.loner
    note = _guardian(n).json()["notifications"][0]["id"]
    # Another guardian: their own list is empty and my notification is a 404 to them.
    assert _kinds(_guardian(n, other.guardian)) == []
    url = f"/v1/notifications/guardian/items/{note}:read"
    assert c.post(url, headers=other.guardian).status_code == 404
    # Filtering by another family's child: 404, never an empty "yes it exists" list.
    assert _guardian(n, other.guardian, student_ref=fam.student_ref).status_code == 404
    assert _kinds(_guardian(n, student_ref=fam.student_ref)) == ["homework_assigned"]
    # A teacher cannot use the guardian route.
    assert c.get("/v1/notifications/guardian", headers=n.r.teacher_a).status_code == 404
    assert c.post(url, headers=n.r.teacher_a).status_code == 404


def test_teacher_sees_only_learners_of_their_own_class_while_shared(n: N) -> None:
    c = n.client
    assert _submit(n, "hw-long").status_code == 200
    (note,) = _teacher_list(n).json()["notifications"]
    url = f"/v1/notifications/teacher/items/{note['id']}:read"
    # Another teacher in the same school, and one in another school: nothing, and 404.
    stranger = _teacher(c, _org_of(n), "stranger@school-a.example")
    _class(c, stranger, "Grade 4 Other")
    for intruder in (stranger, n.r.teacher_b):
        assert _kinds(_teacher_list(n, intruder)) == []
        assert c.post(url, headers=intruder).status_code == 404
    # The guardian withdraws progress sharing: the class teacher stops seeing it at once.
    withdrawn = c.post(
        "/v1/identity/consents:withdraw",
        json={"studentRef": n.r.fam.student_ref, "scopes": ["progress_sharing"]},
        headers=n.r.fam.guardian,
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert _kinds(_teacher_list(n)) == []
    assert c.post(url, headers=n.r.teacher_a).status_code == 404


def _org_of(n: N) -> str:
    with n.r.app.state.school_session_factory() as s:
        from taleem_core.contexts.school.adapters.persistence.models import ClassroomRow

        row = s.scalars(select(ClassroomRow).where(ClassroomRow.class_id == n.r.class_a)).one()
        return str(row.organization_id)


@pytest.mark.parametrize("role", ["mentor", "system", "safeguarding_lead", "subject_author"])
def test_roles_without_notifications_are_denied_by_default(n: N, role: str) -> None:
    headers = {"Authorization": f"Bearer {_token(role, 'someone')}"}
    for url in (
        _learner_url(n.r.fam),
        "/v1/notifications/guardian",
        "/v1/notifications/teacher",
    ):
        assert n.client.get(url, headers=headers).status_code == 403, (role, url)
    assert n.client.post(
        "/v1/notifications/guardian/items/ntf_x:read", headers=headers
    ).status_code == (403)


# --------------------------------------------------------------------------- read state


def test_mark_read_is_idempotent_and_counts_unread(n: N) -> None:
    listed = _learner(n).json()
    assert listed["unread"] == 1
    note = listed["notifications"][0]["id"]
    url = f"{_learner_url(n.r.fam)}/items/{note}:read"
    first = n.client.post(url, headers=n.r.fam.learner)
    assert first.status_code == 200, first.text
    assert first.json()["read"] is True
    # An offline replay of the same mark: the same answer, nothing changes.
    again = n.client.post(url, headers=n.r.fam.learner)
    assert again.status_code == 200 and again.json() == first.json()
    assert _learner(n).json()["unread"] == 0
    # The guardian's own copy is separate and still unread.
    assert _guardian(n).json()["unread"] == 1
    assert (
        n.client.post(
            f"{_learner_url(n.r.fam)}/items/ntf_missing:read", headers=n.r.fam.learner
        ).status_code
        == 404
    )


def test_the_learner_route_is_child_facing_and_gated(n: N) -> None:
    assert is_child_facing(_learner_url(n.r.fam))
    assert not is_child_facing("/v1/notifications/guardian")
    assert not is_child_facing("/v1/notifications/teacher")
    withdrawn = n.client.post(
        "/v1/identity/consents:withdraw",
        json={"studentRef": n.r.fam.student_ref, "scopes": ["learning_data"]},
        headers=n.r.fam.guardian,
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert _learner(n).status_code == 403  # the live learner gate
    assert _guardian(n).status_code == 200  # the guardian keeps theirs


def test_a_withdrawn_learner_is_not_notified(n: N) -> None:
    fam2 = _family(n.client, "second@example.com")
    klass = _class(n.client, n.r.teacher_a, "Grade 4 Gold")
    assert _join(n.client, fam2, klass["join_code"]) == 200
    assert (
        n.client.post(
            "/v1/identity/consents:withdraw",
            json={"studentRef": fam2.student_ref, "scopes": ["learning_data"]},
            headers=fam2.guardian,
        ).status_code
        == 200
    )
    made = n.client.post(
        f"/v1/school/classes/{klass['class_id']}/assignments",
        json={"objectiveCode": OBJECTIVE_CODE, "dueAt": time.time() + 86400},
        headers=n.r.teacher_a,
    )
    assert made.status_code == 201, made.text
    with n.r.app.state.notifications_session_factory() as s:
        roles = [
            r.recipient_role
            for r in s.scalars(
                select(NotificationRow).where(NotificationRow.subject_ref == fam2.student_ref)
            )
        ]
    assert roles == ["guardian"]  # the adult is told; the paused child is not


# --------------------------------------------------------------------------- privacy


def test_privacy_export_and_erasure_cover_notifications(n: N) -> None:
    assert _submit(n, "hw-long").status_code == 200
    ref = n.r.fam.student_ref
    export = n.client.get(f"/v1/privacy/learners/{ref}/export", headers=n.r.fam.guardian)
    assert export.status_code == 200, export.text
    rows = export.json()["sections"]["notifications"]["notifications"]
    assert sorted(r["recipient_role"] for r in rows) == ["guardian", "student", "teacher"]
    req = n.client.post(f"/v1/privacy/learners/{ref}/erasure-requests", headers=n.r.fam.guardian)
    assert req.status_code == 202, req.text
    done = n.client.post(
        f"/v1/privacy/learners/{ref}/erasure:confirm",
        json={"confirmationToken": req.json()["confirmation_token"]},
        headers=n.r.fam.guardian,
    )
    assert done.status_code == 200, done.text
    with n.r.app.state.notifications_session_factory() as s:
        left = s.scalar(
            select(func.count())
            .select_from(NotificationRow)
            .where((NotificationRow.subject_ref == ref) | (NotificationRow.recipient_ref == ref))
        )
    assert left == 0
    # The other family's notifications are untouched.
    assert _guardian(n, n.r.loner.guardian).status_code == 200


def test_retention_class_is_listed_and_unset(n: N) -> None:
    from taleem_core.contexts.privacy.domain.policy import RETENTION_CLASSES

    assert "notifications" in RETENTION_CLASSES
    svc = n.r.app.state.privacy_service
    row = next(x for x in svc.retention_dry_run()["classes"] if x["data_class"] == "notifications")
    assert row["period_seconds"] is None and row["would_purge"] is None


def test_only_the_no_op_delivery_channel_is_wired(n: N) -> None:
    channel = n.r.app.state.notification_service.channel
    assert isinstance(channel, NoOpDeliveryChannel)
    assert channel.name == "none"
