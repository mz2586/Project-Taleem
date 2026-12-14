"""Notifications domain + service (pure, in-memory): routing allowlist, params allowlist, no free
text, safeguarding never notifies, dedupe, the minimal learner copy, the no-op delivery channel,
and the 0034 migration's pinned constants."""

from __future__ import annotations

import ast
import importlib.util
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType

import pytest

from taleem_core.contexts.notifications.adapters.delivery import NoOpDeliveryChannel
from taleem_core.contexts.notifications.adapters.event_sink import NotificationEventSink
from taleem_core.contexts.notifications.application.ports import (
    DeliveryResult,
    OutboundNotice,
)
from taleem_core.contexts.notifications.application.service import NotificationService
from taleem_core.contexts.notifications.domain.notification import (
    AUDIENCES,
    KINDS,
    NOTIFICATION_PREFIX,
    PARAMS,
    ROUTES,
    Audience,
    Kind,
    Notification,
)
from taleem_core.platform.errors import Problem
from taleem_core.ports.domain_events import DomainEvent

_BASE = Path(__file__).resolve().parents[1]
_PKG = _BASE / "src" / "taleem_core" / "contexts" / "notifications"


class Store:
    def __init__(self) -> None:
        self.rows: dict[str, Notification] = {}

    def add(self, notification: Notification) -> bool:
        if any(
            (n.recipient_role, n.recipient_ref, n.dedupe_key)
            == (notification.recipient_role, notification.recipient_ref, notification.dedupe_key)
            for n in self.rows.values()
        ):
            return False
        self.rows[notification.notification_id] = notification
        return True

    def for_recipient(self, role: str, recipient_ref: str, limit: int) -> list[Notification]:
        mine = [
            n
            for n in self.rows.values()
            if n.recipient_role == role and n.recipient_ref == recipient_ref
        ]
        return sorted(mine, key=lambda n: (-n.created_at, n.notification_id))[:limit]

    def get(self, notification_id: str) -> Notification | None:
        return self.rows.get(notification_id)

    def mark_read(self, notification_id: str, at: float) -> None:
        n = self.rows[notification_id]
        if n.read_at is None:
            self.rows[notification_id] = Notification(**{**n.__dict__, "read_at": at})


class Directory:
    def __init__(self) -> None:
        self.guardians = {"stu_a": "gdn_a", "stu_b": "gdn_b"}
        self.active = {"stu_a", "stu_b"}
        self.classes = {"tch_a": {"stu_a"}}

    def guardian_of(self, student_ref: str) -> str | None:
        return self.guardians.get(student_ref)

    def learner_active(self, student_ref: str) -> bool:
        return student_ref in self.active

    def teacher_sees(self, teacher_ref: str, student_refs: Iterable[str]) -> set[str]:
        return set(student_refs) & self.classes.get(teacher_ref, set())


class Channel:
    name = "recording"

    def __init__(self, fail: bool = False) -> None:
        self.notices: list[OutboundNotice] = []
        self.fail = fail

    def deliver(self, notice: OutboundNotice) -> DeliveryResult:
        if self.fail:
            raise RuntimeError("provider down")
        self.notices.append(notice)
        return DeliveryResult(self.name, False, "test")


def _svc(channel: Channel | None = None) -> tuple[NotificationService, Store, Directory]:
    store, directory = Store(), Directory()
    clock = iter(range(1000, 100_000))
    svc = NotificationService(store, directory, lambda: float(next(clock)), channel or Channel())
    return svc, store, directory


def _ev(kind: str, ref: str = "stu_a", **refs: object) -> DomainEvent:
    return DomainEvent(kind, ref, 1.0, refs)  # type: ignore[arg-type]


def test_routing_is_an_allowlist_and_every_route_has_params() -> None:
    assert set(KINDS) == {r.kind.value for r in ROUTES.values()}
    for route in ROUTES.values():
        for audience in route.audiences:
            assert (route.kind, audience) in PARAMS
    svc, store, _ = _svc()
    assert svc.handle(_ev("lesson.published", lesson_id="x")) == []
    assert svc.handle(_ev("homework.assigned")) == []  # no identity ref: nothing
    assert store.rows == {}


@pytest.mark.parametrize(
    "event_type",
    ["safeguarding.concern_raised", "safeguarding.triaged", "concern.raised", "disclosure.flagged"],
)
def test_safeguarding_events_never_notify(event_type: str) -> None:
    svc, store, _ = _svc()
    # Even when the event carries refs a routed kind would use.
    assert svc.handle(_ev(event_type, assignment_id="a1", card_id="c1")) == []
    sink = NotificationEventSink(svc.handle)
    sink.emit(_ev(event_type, assignment_id="a1"))
    assert store.rows == {}
    assert not any(k.startswith(("safeguard", "concern")) for k in KINDS)


def test_params_are_allowlisted_scalars_and_never_free_text() -> None:
    svc, store, _ = _svc()
    created = svc.handle(
        _ev(
            "homework.marked",
            submission_id="sub_1",
            objective_code="M4.FR.1",
            outcome="met",
            feedback="Well done, your answer about your family was lovely",  # not allowlisted
            text="the child's words",  # not allowlisted
        )
    )
    assert {n.recipient_role for n in created} == {"student", "guardian"}
    by_role = {n.recipient_role: n for n in created}
    assert by_role["student"].params == {"submission_id": "sub_1", "objective_code": "M4.FR.1"}
    assert by_role["guardian"].params == {
        "submission_id": "sub_1",
        "objective_code": "M4.FR.1",
        "outcome": "met",
    }
    # A value that is not a short printable ref is dropped, never truncated.
    svc.handle(_ev("homework.returned", submission_id="sub_2", objective_code="x" * 65))
    svc.handle(_ev("homework.returned", "stu_b", submission_id="sub_3", objective_code="a\nb"))
    returned = [n for n in store.rows.values() if n.kind == "homework_returned"]
    assert returned and all("objective_code" not in n.params for n in returned)


def test_child_copy_is_minimal_no_scores_or_pass_fail() -> None:
    svc, _, _ = _svc()
    for event_type, refs in (
        ("unit_check.finished", {"sitting_id": "s1", "unit_key": "u1", "passed": False}),
        (
            "exam.finished",
            {"sitting_id": "e1", "grade_key": "G4", "subject_key": "math", "passed": False},
        ),
        ("grade.promoted", {"promotion_id": "p1", "grade_key": "G4"}),
    ):
        created = {n.recipient_role: n for n in svc.handle(_ev(event_type, **refs))}
        assert "passed" not in created["student"].params
        assert "student_ref" not in created["student"].view()
        if "passed" in refs:
            assert created["guardian"].params["passed"] is False


def test_dedupe_one_notification_per_recipient_per_event() -> None:
    svc, store, _ = _svc()
    event = _ev("report_card.issued", card_id="rpc_1", period_start=1, period_end=2)
    assert len(svc.handle(event)) == 2
    assert svc.handle(event) == []
    assert len(store.rows) == 2
    # A returned answer resubmitted is a new event (attempt-scoped).
    sub = {"submission_id": "sub_1", "teacher_ref": "tch_a"}
    assert len(svc.handle(_ev("homework.submitted", attempt=1, **sub))) == 1
    assert svc.handle(_ev("homework.submitted", attempt=1, **sub)) == []
    assert len(svc.handle(_ev("homework.submitted", attempt=2, **sub))) == 1


def test_recipients_follow_live_relationships() -> None:
    svc, store, directory = _svc()
    # A teacher who cannot see the learner (not their class) is not notified.
    assert (
        svc.handle(_ev("homework.submitted", "stu_b", submission_id="s", teacher_ref="tch_a")) == []
    )
    assert svc.handle(_ev("homework.submitted", submission_id="s", teacher_ref="tch_x")) == []
    # A learner whose gate refuses is not notified; their guardian still is.
    directory.active.discard("stu_a")
    roles = [n.recipient_role for n in svc.handle(_ev("homework.assigned", assignment_id="a1"))]
    assert roles == ["guardian"]
    assert all(n.notification_id.startswith(NOTIFICATION_PREFIX) for n in store.rows.values())


def test_reads_are_recipient_scoped_and_relationship_checked() -> None:
    svc, _, directory = _svc()
    svc.handle(_ev("homework.assigned", assignment_id="a1"))
    (g,) = svc.list_for(role="guardian", actor_ref="gdn_a")["notifications"]
    assert svc.list_for(role="guardian", actor_ref="gdn_b")["notifications"] == []
    with pytest.raises(Problem) as exc:
        svc.mark_read(role="guardian", actor_ref="gdn_b", notification_id=g["id"])
    assert exc.value.status == 404
    with pytest.raises(Problem):
        svc.mark_read(role="student", actor_ref="stu_a", notification_id=g["id"])
    # The child is moved to another guardian: the old guardian stops seeing it.
    directory.guardians["stu_a"] = "gdn_new"
    assert svc.list_for(role="guardian", actor_ref="gdn_a")["notifications"] == []
    with pytest.raises(Problem):
        svc.mark_read(role="guardian", actor_ref="gdn_a", notification_id=g["id"])


def test_delivery_channel_gets_refs_only_and_its_failure_never_loses_the_note() -> None:
    channel = Channel()
    svc, _, _ = _svc(channel)
    svc.handle(_ev("grade.promoted", promotion_id="p1", grade_key="G5"))
    assert {(n.recipient_role, n.kind) for n in channel.notices} == {
        ("student", "grade_promoted"),
        ("guardian", "grade_promoted"),
    }
    assert set(OutboundNotice.__dataclass_fields__) == {
        "notification_id",
        "recipient_role",
        "recipient_ref",
        "kind",
    }
    failing, store, _ = _svc(Channel(fail=True))
    assert len(failing.handle(_ev("grade.promoted", promotion_id="p1", grade_key="G5"))) == 2
    assert len(store.rows) == 2


def test_the_no_op_channel_sends_nothing() -> None:
    result = NoOpDeliveryChannel().deliver(
        OutboundNotice("ntf_1", "guardian", "gdn_a", "exam_done")
    )
    assert result.sent is False and result.channel == "none"


def test_the_sink_never_raises_into_a_producer() -> None:
    def boom(_event: DomainEvent) -> None:
        raise RuntimeError("db down")

    NotificationEventSink(boom).emit(_ev("homework.assigned", assignment_id="a1"))


def test_no_network_or_provider_library_in_the_notifications_context() -> None:
    banned = {"httpx", "requests", "urllib", "smtplib", "socket", "twilio", "boto3", "aiohttp"}
    for path in _PKG.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            for name in names:
                assert name.split(".")[0] not in banned, (path, name)


def _migration() -> ModuleType:
    path = _BASE / "alembic" / "versions" / "0034_notifications.py"
    spec = importlib.util.spec_from_file_location("m0034", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_pins_the_domain_constants() -> None:
    m = _migration()
    assert (m.revision, m.down_revision) == ("0034_notifications", "0031_academic_records")
    assert len(m.revision) <= 32
    assert tuple(m.KINDS) == KINDS
    assert tuple(m.RECIPIENT_ROLES) == AUDIENCES
    assert m.PREFIX == NOTIFICATION_PREFIX
    assert Audience.LEARNER.value == "student" and Kind.EXAM_DONE.value == "exam_done"
