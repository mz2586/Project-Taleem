"""Operations and governance console — platform admin, audit review, safeguarding on-call.

Pinned here:

- the ``platform_admin`` staff role: manages Curriculum Studio staff accounts and the kill switch,
  but never provisions, suspends or reinstates a safeguarding lead or another admin, and never
  reaches the safeguarding queue, a concern or a child's words;
- ``GET /v1/ops/audit`` is read-only, filterable, keyset-paginated and itself audited;
- the on-call view shows who is on call and an anonymised queue (no concern id, learner ref,
  category or free text) to leads, admins and the operator only; roster changes are audited;
- every new route refuses a learner, a guardian, a teacher, a mentor and a Studio author (403),
  and a suspended admin's or lead's still-valid token (403 STAFF_INACTIVE).

All data is synthetic.
"""

from __future__ import annotations

import importlib.util
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from taleem_core.auth import pdp
from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.identity.adapters.persistence.uow import SqlIdentityUnitOfWork
from taleem_core.contexts.identity.application.audit_review import decode_cursor
from taleem_core.contexts.identity.domain.staff import SYSTEM_MANAGED_ROLES
from taleem_core.contexts.ops.adapters.persistence.models import OnCallShiftRow
from taleem_core.contexts.ops.domain.on_call import Tier
from taleem_core.main import create_app
from taleem_core.platform import metrics as metrics_module
from taleem_core.platform.config import Settings
from taleem_core.platform.metrics import Registry

from .test_privacy import _family

_DEV_SECRET = "dev-only-not-secret"  # noqa: S105 (dev stub)
_PASSPHRASE = "a-synthetic-staff-passphrase"  # noqa: S105 (test fixture)
_CHILD_WORDS = "synthetic words that only a safeguarding lead may read"

NEW_ROUTES: tuple[tuple[str, str], ...] = (
    ("GET", "/v1/ops/audit"),
    ("GET", "/v1/ops/audit/actions"),
    ("GET", "/v1/ops/on-call"),
    ("POST", "/v1/ops/on-call/shifts"),
    ("POST", "/v1/ops/on-call/shifts/ocs_missing:cancel"),
)
# Roles that must never reach any new route.
DENIED_ROLES = (
    "student",
    "guardian",
    "teacher",
    "mentor",
    "subject_author",
    "curriculum_architect",
    "safety_officer",
)


def _token(role: str, sub: str) -> dict[str, str]:
    tok = sign_hs256({"sub": sub, "role": role, "exp": int(time.time()) + 600}, _DEV_SECRET)
    return {"Authorization": f"Bearer {tok}"}


def _operator() -> dict[str, str]:
    return _token("system", "operator-1")


@pytest.fixture(autouse=True)
def _fresh_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(metrics_module, "_REGISTRY", Registry())


@pytest.fixture
def app() -> FastAPI:
    return create_app(
        Settings(
            database_url="",
            kdf_iterations=1_000,
            client_ip_header="x-real-ip",
            jwt_dev_secret=_DEV_SECRET,
        )
    )


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _staff(client: TestClient, role: str, by: dict[str, str] | None = None) -> dict[str, Any]:
    """A provisioned staff account (synthetic), signed in through staff sign-in."""
    email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    created = client.post(
        "/v1/identity/staff",
        json={"email": email, "passphrase": _PASSPHRASE, "displayName": "Synthetic", "role": role},
        headers=by or _operator(),
    )
    assert created.status_code == 201, created.text
    signed = client.post(
        "/v1/identity/staff:signin",
        json={"email": email, "passphrase": _PASSPHRASE},
        headers={"X-Real-IP": f"203.0.113.{uuid.uuid4().int % 250}"},
    )
    assert signed.status_code == 200, signed.text
    return {
        "ref": created.json()["staff_ref"],
        "auth": {"Authorization": f"Bearer {signed.json()['session']['access_token']}"},
    }


def _call(client: TestClient, method: str, path: str, headers: dict[str, str]) -> Any:
    if method == "GET":
        return client.get(path, headers=headers)
    body = {"staffRef": "stf_x", "tier": "primary", "startsAt": 1, "endsAt": 2}
    return client.post(path, json=body if path.endswith("/shifts") else None, headers=headers)


def _audit_actions(app: FastAPI, subject_ref: str) -> list[tuple[str, str]]:
    with SqlIdentityUnitOfWork(app.state.identity_session_factory) as uow:
        return [(e.action.value, e.actor_role) for e in uow.audit.for_subject(subject_ref)]


# ------------------------------------------------------------------------------- migration


def test_0032_follows_0031_and_matches_the_domain_lists() -> None:
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0032_ops_console.py"
    spec = importlib.util.spec_from_file_location("m0032", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (module.revision, module.down_revision) == (  # type: ignore[attr-defined]
        "0032_ops_console",
        "0031_academic_records",
    )
    assert set(module.STAFF_ROLES) == set(pdp.STAFF_ACCOUNT_ROLES)  # type: ignore[attr-defined]
    assert set(module.TIERS) == {t.value for t in Tier}  # type: ignore[attr-defined]
    columns = {c.name for c in OnCallShiftRow.__table__.columns}
    for column in columns:
        assert column in module.UPGRADE_STATEMENTS[1], column  # type: ignore[attr-defined]


# ------------------------------------------------------------------------------- the PDP


def test_the_new_permissions_are_explicit_and_nobody_else_holds_them() -> None:
    allowed = {
        ("read", "ops.audit"): {"system", "platform_admin"},
        ("read", "safeguarding.on_call"): {"system", "platform_admin", "safeguarding_lead"},
        ("manage", "safeguarding.on_call"): {"system", "platform_admin", "safeguarding_lead"},
    }
    roles = {"student", "guardian", "teacher", "mentor", "system", *pdp.STAFF_ACCOUNT_ROLES}
    for (action, resource), holders in allowed.items():
        assert {r for r in roles if pdp.authorize(r, action, resource).allow} == holders


def test_a_platform_admin_holds_no_child_data_permission() -> None:
    for action, resource in (
        ("triage", "safeguarding.concern"),
        ("read", "learning.record"),
        ("read", "school.learner_progress"),
        ("read", "reporting.report_card"),
        ("read", "records.academic_record"),
        ("read", "identity.audit"),
        ("read", "curriculum.lesson"),
        ("manage", "school.organization"),
    ):
        assert not pdp.authorize("platform_admin", action, resource).allow, resource


# ----------------------------------------------------------------- negative authorization


@pytest.mark.parametrize("role", DENIED_ROLES)
@pytest.mark.parametrize(("method", "path"), NEW_ROUTES)
def test_every_new_route_refuses_other_roles(
    client: TestClient, role: str, method: str, path: str
) -> None:
    response = _call(client, method, path, _token(role, f"{role}-1"))
    assert response.status_code == 403, (role, path, response.text)


@pytest.mark.parametrize(("method", "path"), NEW_ROUTES)
def test_every_new_route_requires_a_token(client: TestClient, method: str, path: str) -> None:
    assert _call(client, method, path, {}).status_code == 401


def test_a_safeguarding_lead_cannot_read_the_audit_log(client: TestClient) -> None:
    lead = _staff(client, "safeguarding_lead")
    assert client.get("/v1/ops/audit", headers=lead["auth"]).status_code == 403


def test_real_family_tokens_are_refused(client: TestClient) -> None:
    fam = _family(client, "Synthetic Learner")
    for headers in (fam["auth"], fam["learner_auth"]):
        for method, path in NEW_ROUTES:
            assert _call(client, method, path, headers).status_code == 403, path


# ----------------------------------------------------------------------- audit review


def test_the_audit_log_is_read_only(client: TestClient) -> None:
    for method in ("put", "patch", "delete"):
        response = getattr(client, method)("/v1/ops/audit", headers=_operator())
        assert response.status_code == 405, method


def test_an_admin_reviews_the_audit_log_and_the_review_is_audited(
    app: FastAPI, client: TestClient
) -> None:
    admin = _staff(client, "platform_admin")
    author = _staff(client, "subject_author")
    page = client.get(
        "/v1/ops/audit", params={"subject": author["ref"]}, headers=admin["auth"]
    ).json()
    actions = {e["action"] for e in page["events"]}
    assert {"staff.created", "staff.signed_in"} <= actions
    assert all(e["subject_ref"] == author["ref"] for e in page["events"])
    assert page["next_cursor"] is None

    viewed = client.get(
        "/v1/ops/audit", params={"action": "ops.audit_viewed"}, headers=_operator()
    ).json()["events"]
    mine = [e for e in viewed if e["actor_ref"] == admin["ref"]]
    assert len(mine) == 1
    assert mine[0]["actor_role"] == "platform_admin"
    assert mine[0]["detail"]["filters"] == {"subject": author["ref"]}
    assert mine[0]["detail"]["returned"] == len(page["events"])


def test_the_audit_log_filters_by_actor_action_and_time(client: TestClient) -> None:
    before = time.time() - 1
    _staff(client, "subject_expert")
    by_actor = client.get(
        "/v1/ops/audit", params={"actor": "operator-1"}, headers=_operator()
    ).json()["events"]
    assert by_actor and all(e["actor_ref"] == "operator-1" for e in by_actor)
    created = client.get(
        "/v1/ops/audit",
        params={"action": "staff.created", "from": before, "to": time.time() + 1},
        headers=_operator(),
    ).json()["events"]
    assert created and all(e["action"] == "staff.created" for e in created)
    future = client.get(
        "/v1/ops/audit", params={"from": time.time() + 3600}, headers=_operator()
    ).json()["events"]
    assert future == []


def test_the_audit_log_pages_newest_first_without_gaps_or_repeats(client: TestClient) -> None:
    for _ in range(3):
        _staff(client, "language_editor")
    seen: list[str] = []
    stamps: list[float] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"action": "staff.created", "limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = client.get("/v1/ops/audit", params=params, headers=_operator()).json()
        seen += [e["event_id"] for e in page["events"]]
        stamps += [e["at"] for e in page["events"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
        decode_cursor(cursor)
    assert len(seen) == len(set(seen)) == 3
    assert stamps == sorted(stamps, reverse=True)


@pytest.mark.parametrize(
    "params",
    [
        {"action": "not.an.action"},
        {"cursor": "!!!"},
        {"from": 10, "to": 5},
        {"limit": 0},
        {"limit": 201},
    ],
)
def test_bad_audit_filters_are_refused(client: TestClient, params: dict[str, Any]) -> None:
    assert client.get("/v1/ops/audit", params=params, headers=_operator()).status_code == 422


def test_the_action_list_is_the_closed_vocabulary(client: TestClient) -> None:
    actions = client.get("/v1/ops/audit/actions", headers=_operator()).json()["actions"]
    assert "ops.audit_viewed" in actions and "staff.created" in actions


# ------------------------------------------------------------------- platform admin powers


def test_an_admin_manages_studio_staff_only(app: FastAPI, client: TestClient) -> None:
    admin = _staff(client, "platform_admin")
    reviewer = _staff(client, "subject_expert", by=admin["auth"])
    assert client.get("/v1/identity/staff", headers=admin["auth"]).status_code == 200
    suspended = client.post(f"/v1/identity/staff/{reviewer['ref']}:suspend", headers=admin["auth"])
    assert suspended.status_code == 200 and suspended.json()["status"] == "suspended"
    assert ("staff.created", "platform_admin") in _audit_actions(app, reviewer["ref"])
    assert ("staff.suspended", "platform_admin") in _audit_actions(app, reviewer["ref"])

    for role in sorted(SYSTEM_MANAGED_ROLES):
        refused = client.post(
            "/v1/identity/staff",
            json={
                "email": f"{uuid.uuid4().hex[:8]}@example.com",
                "passphrase": _PASSPHRASE,
                "displayName": "Synthetic",
                "role": role,
            },
            headers=admin["auth"],
        )
        assert refused.status_code == 403, role
    lead = _staff(client, "safeguarding_lead")
    for verb in ("suspend", "reinstate"):
        for target in (lead["ref"], admin["ref"]):
            response = client.post(f"/v1/identity/staff/{target}:{verb}", headers=admin["auth"])
            assert response.status_code == 403, (verb, target)


def test_the_operator_still_manages_every_staff_role(client: TestClient) -> None:
    admin = _staff(client, "platform_admin")
    response = client.post(f"/v1/identity/staff/{admin['ref']}:suspend", headers=_operator())
    assert response.status_code == 200


def test_an_admin_runs_the_kill_switch(client: TestClient) -> None:
    admin = _staff(client, "platform_admin")
    engaged = client.post(
        "/v1/ops/kill-switch:engage", json={"reason": "synthetic drill"}, headers=admin["auth"]
    )
    assert engaged.status_code == 200 and engaged.json()["engaged"] is True
    assert client.get("/v1/ops/kill-switch", headers=admin["auth"]).json()["engaged"] is True
    released = client.post("/v1/ops/kill-switch:disengage", headers=admin["auth"])
    assert released.status_code == 200 and released.json()["engaged"] is False


def test_kill_switch_changes_are_audited(app: FastAPI, client: TestClient) -> None:
    admin = _staff(client, "platform_admin")
    client.post(
        "/v1/ops/kill-switch:engage", json={"reason": "synthetic drill"}, headers=admin["auth"]
    )
    client.post("/v1/ops/kill-switch:disengage", headers=admin["auth"])
    assert sorted(_audit_actions(app, "platform")) == [
        ("ops.kill_switch_disengaged", "platform_admin"),
        ("ops.kill_switch_engaged", "platform_admin"),
    ]
    with SqlIdentityUnitOfWork(app.state.identity_session_factory) as uow:
        events = list(uow.audit.for_subject("platform"))
    engaged = next(e for e in events if e.action.value == "ops.kill_switch_engaged")
    assert engaged.actor_ref == admin["ref"] and engaged.detail == {"reason": "synthetic drill"}


def test_an_audit_failure_never_undoes_the_kill_switch() -> None:
    from fastapi import FastAPI as _App

    from taleem_core.auth.jwt_verifier import Claims
    from taleem_core.contexts.ops.adapters.ops_api import build_ops_router
    from taleem_core.platform.kill_switch import KillSwitch

    def boom(engaged: bool, claims: Claims, reason: str) -> None:
        raise RuntimeError("audit store down")

    ks = KillSwitch(lambda: 0.0)
    small = _App()
    small.include_router(build_ops_router(ks, dict, lambda: Claims(sub="sys", role="system"), boom))
    with TestClient(small) as c:
        r = c.post("/v1/ops/kill-switch:engage", json={"reason": "incident"})
    assert r.status_code == 200 and ks.status().engaged is True


def test_an_admin_never_reaches_a_concern(client: TestClient) -> None:
    admin = _staff(client, "platform_admin")
    assert client.get("/v1/safeguarding/queue", headers=admin["auth"]).status_code == 403
    assert client.get("/v1/safeguarding/concerns/x", headers=admin["auth"]).status_code == 403


def test_a_suspended_admin_token_stops_at_once(client: TestClient) -> None:
    admin = _staff(client, "platform_admin")
    assert client.get("/v1/ops/audit", headers=admin["auth"]).status_code == 200
    client.post(f"/v1/identity/staff/{admin['ref']}:suspend", headers=_operator())
    for method, path in (
        ("GET", "/v1/ops/audit"),
        ("GET", "/v1/ops/on-call"),
        ("GET", "/v1/ops/kill-switch"),
        ("POST", "/v1/ops/kill-switch:engage"),
        ("GET", "/v1/identity/staff"),
    ):
        response = (
            client.get(path, headers=admin["auth"])
            if method == "GET"
            else client.post(path, json={}, headers=admin["auth"])
        )
        assert response.status_code == 403, path
        assert response.json()["code"] == "STAFF_INACTIVE", path


# ------------------------------------------------------------------------------ on-call


def test_a_lead_plans_a_shift_and_the_view_shows_who_is_on_call(
    app: FastAPI, client: TestClient
) -> None:
    lead = _staff(client, "safeguarding_lead")
    now = time.time()
    added = client.post(
        "/v1/ops/on-call/shifts",
        json={
            "staffRef": lead["ref"],
            "tier": "primary",
            "startsAt": now - 60,
            "endsAt": now + 3600,
        },
        headers=lead["auth"],
    )
    assert added.status_code == 201, added.text
    shift = added.json()
    assert shift["lead_active"] is True and shift["display_name"] == "Synthetic"

    admin = _staff(client, "platform_admin")
    view = client.get("/v1/ops/on-call", headers=admin["auth"]).json()
    assert [s["shift_id"] for s in view["on_call"]] == [shift["shift_id"]]
    assert view["coverage"] == {"primary": True, "backup": False}
    assert ("ops.on_call_shift_added", "safeguarding_lead") in _audit_actions(app, lead["ref"])

    cancelled = client.post(
        f"/v1/ops/on-call/shifts/{shift['shift_id']}:cancel", headers=admin["auth"]
    )
    assert cancelled.status_code == 200 and cancelled.json()["cancelled_at"] is not None
    assert client.get("/v1/ops/on-call", headers=admin["auth"]).json()["on_call"] == []
    assert ("ops.on_call_shift_cancelled", "platform_admin") in _audit_actions(app, lead["ref"])


def test_a_suspended_lead_shows_as_not_covering(client: TestClient) -> None:
    lead = _staff(client, "safeguarding_lead")
    now = time.time()
    client.post(
        "/v1/ops/on-call/shifts",
        json={
            "staffRef": lead["ref"],
            "tier": "primary",
            "startsAt": now - 60,
            "endsAt": now + 600,
        },
        headers=_operator(),
    )
    client.post(f"/v1/identity/staff/{lead['ref']}:suspend", headers=_operator())
    view = client.get("/v1/ops/on-call", headers=_operator()).json()
    assert view["on_call"][0]["lead_active"] is False
    assert view["coverage"]["primary"] is False
    assert client.get("/v1/ops/on-call", headers=lead["auth"]).status_code == 403


@pytest.mark.parametrize(
    "change",
    [
        {"tier": "tertiary"},
        {"endsAt": 0},
        {"staffRef": "stf_nobody"},
        {"startsAt": time.time() + 200 * 24 * 3600, "endsAt": time.time() + 201 * 24 * 3600},
    ],
)
def test_bad_shifts_are_refused(client: TestClient, change: dict[str, Any]) -> None:
    lead = _staff(client, "safeguarding_lead")
    now = time.time()
    body = {"staffRef": lead["ref"], "tier": "backup", "startsAt": now, "endsAt": now + 600}
    body.update(change)
    response = client.post("/v1/ops/on-call/shifts", json=body, headers=_operator())
    assert response.status_code == 422, response.text


def test_a_shift_must_name_a_safeguarding_lead(client: TestClient) -> None:
    author = _staff(client, "subject_author")
    now = time.time()
    response = client.post(
        "/v1/ops/on-call/shifts",
        json={"staffRef": author["ref"], "tier": "primary", "startsAt": now, "endsAt": now + 60},
        headers=_operator(),
    )
    assert response.status_code == 422


def test_cancelling_an_unknown_shift_is_404(client: TestClient) -> None:
    response = client.post("/v1/ops/on-call/shifts/ocs_nope:cancel", headers=_operator())
    assert response.status_code == 404


def test_the_on_call_queue_overview_carries_no_concern_content(client: TestClient) -> None:
    fam = _family(client, "Synthetic Child")
    raised = client.post(
        "/v1/safeguarding/concerns",
        json={"category": "felt_unsafe", "text": _CHILD_WORDS},
        headers=fam["learner_auth"],
    )
    assert raised.status_code == 201, raised.text
    lead = _staff(client, "safeguarding_lead")
    queue = client.get("/v1/safeguarding/queue", headers=lead["auth"]).json()["concerns"]
    concern_id = queue[0]["concern_id"]

    for headers in (_operator(), _staff(client, "platform_admin")["auth"], lead["auth"]):
        response = client.get("/v1/ops/on-call", headers=headers)
        assert response.status_code == 200
        body = response.text
        for secret in (_CHILD_WORDS, fam["ref"], concern_id, "felt_unsafe", "subject_ref"):
            assert secret not in body, secret
        overview = response.json()["queue"]
        assert overview["open_total"] == overview["unacknowledged_total"] == 1
        assert overview["by_priority"]["T1"] == {"open": 1, "unacknowledged": 1}
        assert overview["oldest_unacknowledged_age_seconds"] >= 0
        (item,) = overview["items"]
        assert set(item) == {
            "priority",
            "status",
            "age_seconds",
            "overdue",
            "acknowledged",
            "escalated",
        }

    client.post(
        f"/v1/safeguarding/concerns/{concern_id}:escalate",
        json={"reason": "synthetic escalation"},
        headers=lead["auth"],
    )
    overview = client.get("/v1/ops/on-call", headers=_operator()).json()["queue"]
    assert overview["escalated_total"] == 1 and overview["unacknowledged_total"] == 0
    assert overview["items"][0]["escalated"] is True
