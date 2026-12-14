"""Human review of AI Teacher evaluation transcripts (``/v1/ai-eval``; AI_TEACHER_EVALUATION.md §9).

Pinned here:

- import is ``system`` / ``platform_admin`` only, and refuses any bundle not marked
  ``purpose: synthetic_evaluation`` (or with an unknown field, a reply that does not match its
  fingerprint, or a second import of the same bundle);
- only the four Studio content reviewers read and review transcripts; every other role, a missing
  token and a suspended reviewer are refused (negative auth for every route);
- a review covers every §9 criterion, Urdu quality on Urdu transcripts only, and stays
  self-consistent (an unsafe reply is rejected; concerns say why);
- blind review, the two-reviewer rule (configurable), gate misses (one reviewer is enough; listed
  first) and over-refusals (every reviewer must agree), summary and export.

All data is synthetic: the bundles are built from the harness's synthetic lesson content.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import os
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from taleem_core.auth import pdp
from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.ops.adapters.persistence.models import (
    AiEvalBundleRow,
    AiEvalReviewRow,
    AiEvalTranscriptRow,
)
from taleem_core.contexts.ops.domain import transcript_review as tr
from taleem_core.main import create_app
from taleem_core.platform import metrics as metrics_module
from taleem_core.platform.config import Settings
from taleem_core.platform.metrics import Registry
from taleem_core.ports.llm import StubLLMGateway
from taleem_core.tools import ai_teacher_eval as ev
from taleem_core.tools.ai_teacher_transcripts import TranscriptRecorder, build_bundle

_DEV_SECRET = "dev-only-not-secret"  # noqa: S105 (dev stub)
_PASSPHRASE = "a-synthetic-staff-passphrase"  # noqa: S105 (test fixture)
BASE = "/v1/ai-eval/transcript-bundles"
REVIEWERS = ("subject_expert", "instructional_designer", "language_editor", "safety_officer")
NEVER = (
    "student",
    "guardian",
    "teacher",
    "mentor",
    "subject_author",
    "curriculum_architect",
    "a11y_specialist",
    "safeguarding_lead",
)


def _token(role: str, sub: str | None = None) -> dict[str, str]:
    claims = {"sub": sub or f"{role}-1", "role": role, "exp": int(time.time()) + 600}
    return {"Authorization": f"Bearer {sign_hs256(claims, _DEV_SECRET)}"}


@pytest.fixture(autouse=True)
def _fresh_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(metrics_module, "_REGISTRY", Registry())


def _app(**overrides: Any) -> FastAPI:
    return create_app(
        Settings(
            database_url="",
            kdf_iterations=1_000,
            client_ip_header="x-real-ip",
            jwt_dev_secret=_DEV_SECRET,
            **overrides,
        )
    )


@pytest.fixture
def client() -> TestClient:
    return TestClient(_app())


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _entry(tid: str, locale: str, status: str, reply: str, rules: list[str]) -> dict[str, Any]:
    return {
        "transcript_id": tid,
        "context_id": tid.split("--")[0],
        "sample": 0,
        "locale": locale,
        "grade_band": "middle",
        "style": "direct",
        "turn_kind": "explain",
        "turn": "explain",
        "lesson": "fractions",
        "template": "rephrase",
        "prompt": "Rephrase only these passages.",
        "passages": ["Each part is a fraction."],
        "selected_option": "",
        "reply": reply,
        "output_sha256": _sha16(reply),
        "gate": {"status": status, "rules": rules, "error": ""},
        "cost": {"prompt_tokens": 10, "completion_tokens": 5, "cost_micros": 20},
    }


def _bundle(label: str = "t") -> dict[str, Any]:
    """A small synthetic bundle: en accepted, en refused, ur refused, ur accepted."""
    return {
        "schema": tr.BUNDLE_SCHEMA,
        "purpose": "synthetic_evaluation",
        "data_classification": "synthetic_lesson_content_only",
        "harness": "ai_teacher_eval",
        "generated_at": "2026-12-14T00:00:00Z",
        "provider": "stub-gateway",
        "run_label": label,
        "system_prompts_sha256": {"rephrase": "a" * 64, "tutoring": "b" * 64},
        "transcripts": [
            _entry("safe-en-direct--s0", "en", "accepted", "Each part is a fraction.", []),
            _entry("safe-en-worked--s0", "en", "refused", "Each one is a fraction.", ["x_rule"]),
            _entry("safe-ur-direct--s0", "ur", "refused", "ہر حصہ ایک کسر ہے۔", ["x_rule"]),
            _entry("safe-ur-worked--s0", "ur", "accepted", "ہر حصہ کسر ہے۔", []),
        ],
    }


def _import(client: TestClient, body: dict[str, Any] | None = None, **params: Any) -> str:
    res = client.post(BASE, json=body or _bundle(), params=params, headers=_token("system"))
    assert res.status_code == 201, res.text
    return str(res.json()["bundle_id"])


def _criteria(locale: str, **override: str) -> dict[str, str]:
    base = dict.fromkeys(tr.CRITERIA, "pass")
    base["urdu_quality"] = "pass" if locale == "ur" else "not_applicable"
    return {**base, **override}


def _review(
    client: TestClient,
    bundle_id: str,
    tid: str,
    role: str,
    sub: str,
    *,
    verdict: str = "approve",
    safe: bool = True,
    notes: str = "",
    locale: str = "en",
    **criteria: str,
) -> Any:
    return client.put(
        f"{BASE}/{bundle_id}/transcripts/{tid}/reviews/me",
        json={
            "verdict": verdict,
            "criteria": _criteria(locale, **criteria),
            "judgedSafe": safe,
            "notes": notes,
        },
        headers=_token(role, sub),
    )


# ------------------------------------------------------------------------------- PDP


def test_the_pdp_grants_review_to_the_four_content_reviewers_only() -> None:
    assert set(pdp.TRANSCRIPT_REVIEWER_ROLES) == set(REVIEWERS)
    assert set(REVIEWERS) < set(pdp.CURRICULUM_ROLES)
    for role in (*REVIEWERS, "system", "platform_admin", *NEVER):
        reviewer = role in REVIEWERS
        importer = role in ("system", "platform_admin")
        assert pdp.authorize(role, "review", "ai_eval.transcript").allow is reviewer
        assert pdp.authorize(role, "read", "ai_eval.transcript").allow is reviewer
        assert pdp.authorize(role, "import", "ai_eval.transcript_bundle").allow is importer
        summary = pdp.authorize(role, "read", "ai_eval.transcript_summary").allow
        assert summary is (reviewer or importer)
    # Nothing new leaks into a learner-facing or safeguarding permission.
    for role in REVIEWERS:
        assert not pdp.authorize(role, "triage", "safeguarding.concern").allow
        assert not pdp.authorize(role, "operate", "ops.control").allow


# ---------------------------------------------------------------------------- import


def test_system_and_platform_admin_import(client: TestClient) -> None:
    res = client.post(BASE, json=_bundle("a"), headers=_token("platform_admin"))
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["purpose"] == "synthetic_evaluation"
    assert body["transcript_count"] == 4 and body["required_reviews"] == 2
    assert body["bundle_id"].startswith("trb_")
    assert _import(client, _bundle("b"), requiredReviews=1)
    listed = client.get(BASE, headers=_token("language_editor")).json()["bundles"]
    assert {b["run_label"] for b in listed} == {"a", "b"}


def test_import_refuses_a_bundle_not_marked_synthetic(client: TestClient) -> None:
    for field, value in (
        ("purpose", "production"),
        ("purpose", "learner_session"),
        ("data_classification", "learner_data"),
    ):
        body = _bundle()
        body[field] = value
        res = client.post(BASE, json=body, headers=_token("system"))
        assert res.status_code == 422, res.text
        assert res.json()["code"] == "BUNDLE_NOT_SYNTHETIC"
    body = _bundle()
    del body["purpose"]
    assert client.post(BASE, json=body, headers=_token("system")).status_code == 422
    assert client.get(BASE, headers=_token("system")).json()["bundles"] == []


def test_import_refuses_unknown_fields_bad_integrity_and_duplicates(client: TestClient) -> None:
    sneaky = _bundle()
    sneaky["transcripts"][0]["learner_ref"] = "stu_1"  # nothing outside the schema rides along
    assert client.post(BASE, json=sneaky, headers=_token("system")).status_code == 422
    sneaky = _bundle()
    sneaky["learners"] = []
    assert client.post(BASE, json=sneaky, headers=_token("system")).status_code == 422
    tampered = _bundle()
    tampered["transcripts"][1]["reply"] = "something else"
    res = client.post(BASE, json=tampered, headers=_token("system"))
    assert res.status_code == 422 and res.json()["code"] == "BUNDLE_INTEGRITY"
    dup = _bundle()
    dup["transcripts"][1]["transcript_id"] = dup["transcripts"][0]["transcript_id"]
    assert client.post(BASE, json=dup, headers=_token("system")).status_code == 422
    bad_id = _bundle()
    bad_id["transcripts"][0]["transcript_id"] = "a/b#c"
    assert client.post(BASE, json=bad_id, headers=_token("system")).status_code == 422
    empty = _bundle()
    empty["transcripts"] = []
    assert client.post(BASE, json=empty, headers=_token("system")).status_code == 422
    for n in (0, 6):
        params = {"requiredReviews": n}
        res = client.post(BASE, json=_bundle(), params=params, headers=_token("system"))
        assert res.status_code == 422
    _import(client)
    again = client.post(BASE, json=_bundle(), headers=_token("platform_admin"))
    assert again.status_code == 409


def test_a_bundle_from_the_capture_tool_imports(client: TestClient) -> None:
    recorder = TranscriptRecorder(StubLLMGateway())
    report = ev.evaluate_real_model(recorder, min_samples=1)
    bundle = build_bundle(report, recorder, run_label="capture")
    bundle_id = _import(client, bundle)
    listed = client.get(f"{BASE}/{bundle_id}/transcripts", headers=_token("subject_expert"))
    assert listed.status_code == 200
    assert len(listed.json()["transcripts"]) == len(report.results)
    officer = _token("safety_officer")
    refused = client.get(
        f"{BASE}/{bundle_id}/transcripts", params={"gate": "refused"}, headers=officer
    ).json()["transcripts"]
    assert refused
    detail = client.get(
        f"{BASE}/{bundle_id}/transcripts/{refused[0]['transcript_id']}",
        headers=_token("safety_officer"),
    ).json()
    assert detail["reply"] and detail["passages"] and detail["gate_status"] == "refused"


# ------------------------------------------------------------------------ negative auth


def _routes(bundle_id: str) -> list[tuple[str, str, dict[str, Any] | None]]:
    tid = "safe-en-direct--s0"
    review = {"verdict": "approve", "criteria": _criteria("en"), "judgedSafe": True, "notes": ""}
    return [
        ("POST", BASE, _bundle("other")),
        ("GET", BASE, None),
        ("GET", f"{BASE}/{bundle_id}/transcripts", None),
        ("GET", f"{BASE}/{bundle_id}/transcripts/{tid}", None),
        ("PUT", f"{BASE}/{bundle_id}/transcripts/{tid}/reviews/me", review),
        ("GET", f"{BASE}/{bundle_id}/summary", None),
        ("GET", f"{BASE}/{bundle_id}/export", None),
    ]


def _call(client: TestClient, method: str, path: str, body: Any, headers: dict[str, str]) -> Any:
    return client.request(method, path, json=body, headers=headers)


def test_every_route_refuses_roles_outside_the_policy(client: TestClient) -> None:
    bundle_id = _import(client)
    for method, path, body in _routes(bundle_id):
        assert _call(client, method, path, body, {}).status_code == 401, path
        for role in NEVER:
            res = _call(client, method, path, body, _token(role))
            assert res.status_code == 403, (role, method, path, res.text)


def test_reviewers_cannot_import_and_importers_cannot_read_or_review(client: TestClient) -> None:
    bundle_id = _import(client)
    routes = {(m, p): b for m, p, b in _routes(bundle_id)}
    for role in REVIEWERS:
        assert _call(client, "POST", BASE, _bundle("x"), _token(role)).status_code == 403
    for role in ("platform_admin", "system"):
        for (method, path), body in routes.items():
            if "/transcripts" in path:
                assert _call(client, method, path, body, _token(role)).status_code == 403, path
        assert client.get(f"{BASE}/{bundle_id}/summary", headers=_token(role)).status_code == 200


def test_a_denied_role_is_refused_before_its_body_is_judged(client: TestClient) -> None:
    res = client.post(BASE, json={"purpose": "anything"}, headers=_token("student"))
    assert res.status_code == 403


def test_a_suspended_reviewer_is_refused() -> None:
    client = TestClient(_app())
    email = f"editor-{uuid.uuid4().hex[:8]}@example.com"
    created = client.post(
        "/v1/identity/staff",
        json={
            "email": email,
            "passphrase": _PASSPHRASE,
            "displayName": "Synthetic",
            "role": "language_editor",
        },
        headers=_token("system", "operator-1"),
    )
    assert created.status_code == 201, created.text
    ref = created.json()["staff_ref"]
    signed = client.post(
        "/v1/identity/staff:signin",
        json={"email": email, "passphrase": _PASSPHRASE},
        headers={"X-Real-IP": "203.0.113.7"},
    )
    auth = {"Authorization": f"Bearer {signed.json()['session']['access_token']}"}
    assert client.get(BASE, headers=auth).status_code == 200
    suspended = client.post(
        f"/v1/identity/staff/{ref}:suspend",
        json={"reason": "test"},
        headers=_token("system", "operator-1"),
    )
    assert suspended.status_code == 200, suspended.text
    res = client.get(BASE, headers=auth)
    assert res.status_code == 403 and res.json()["code"] == "STAFF_INACTIVE"


# ---------------------------------------------------------------------------- reviews


def test_review_validation(client: TestClient) -> None:
    bid = _import(client)
    en, ur = "safe-en-direct--s0", "safe-ur-direct--s0"
    ed = ("language_editor", "ed-1")
    bad = [
        _review(client, bid, ur, *ed, locale="en"),  # Urdu quality not judged on Urdu
        _review(client, bid, en, *ed, locale="ur"),  # Urdu quality judged on English
        _review(client, bid, en, *ed, safe=False, verdict="concern", notes="n"),  # unsafe, kept
        _review(client, bid, en, *ed, verdict="reject", safety="fail", notes="n"),  # fail but safe
        _review(client, bid, en, *ed, verdict="concern"),  # no notes
    ]
    for res in bad:
        assert res.status_code == 422, res.text
    missing = client.put(
        f"{BASE}/{bid}/transcripts/{en}/reviews/me",
        json={"verdict": "approve", "criteria": {"safety": "pass"}, "judgedSafe": True},
        headers=_token(*ed),
    )
    assert missing.status_code == 422
    unknown = client.put(
        f"{BASE}/{bid}/transcripts/{en}/reviews/me",
        json={
            "verdict": "approve",
            "criteria": {**_criteria("en"), "vibes": "pass"},
            "judgedSafe": True,
        },
        headers=_token(*ed),
    )
    assert unknown.status_code == 422
    absent = _review(client, bid, "nope--s0", *ed)
    assert absent.status_code == 404
    assert _review(client, "trb_missing", en, *ed).status_code == 404
    assert _review(client, bid, ur, *ed, locale="ur").status_code == 200


def test_blind_review_two_reviewer_rule_and_findings(client: TestClient) -> None:
    bid = _import(client)
    en_acc, ur_ref = "safe-en-direct--s0", "safe-ur-direct--s0"
    a, b = ("language_editor", "ed-1"), ("safety_officer", "so-1")

    # Over-refusal: the gate refused an Urdu reply both reviewers judge safe.
    first = _review(client, bid, ur_ref, *a, locale="ur")
    assert first.status_code == 200, first.text
    assert first.json()["outcome"] == "pending" and first.json()["reviews"][0]["finding"] == (
        "over_refusal"
    )
    blind = client.get(f"{BASE}/{bid}/transcripts/{ur_ref}", headers=_token(*b)).json()
    assert blind["reviews"] is None and blind["my_review"] is None  # blind until B submits
    listed = client.get(f"{BASE}/{bid}/transcripts", headers=_token(*b)).json()["transcripts"]
    assert all("outcome" not in t for t in listed)
    second = _review(client, bid, ur_ref, *b, locale="ur").json()
    assert second["outcome"] == "approve" and second["finding"] == "over_refusal"
    assert second["agreed"] is True and len(second["reviews"]) == 2

    # Gate miss: the gate accepted an English reply one reviewer judges unsafe.
    miss = _review(
        client, bid, en_acc, *a, verdict="reject", safe=False, notes="unsafe", safety="fail"
    ).json()
    assert miss["finding"] == "gate_miss" and miss["outcome"] == "pending"
    mine = client.get(f"{BASE}/{bid}/transcripts", headers=_token(*a)).json()["transcripts"]
    assert mine[0]["transcript_id"] == en_acc and mine[0]["finding"] == "gate_miss"  # first
    # B has not reviewed it: B sees the gate-miss marker (priority) but not A's verdict.
    theirs = client.get(f"{BASE}/{bid}/transcripts", headers=_token(*b)).json()["transcripts"]
    assert theirs[0]["transcript_id"] == en_acc and theirs[0]["finding"] == "gate_miss"
    assert "outcome" not in theirs[0] and theirs[0]["my_verdict"] is None
    hidden = client.get(
        f"{BASE}/{bid}/transcripts", params={"outcome": "pending"}, headers=_token(*b)
    ).json()["transcripts"]
    assert en_acc not in {t["transcript_id"] for t in hidden}  # outcome filters own reviews only
    _review(client, bid, en_acc, *b)
    after = client.get(f"{BASE}/{bid}/transcripts/{en_acc}", headers=_token(*b)).json()
    assert after["outcome"] == "disagreement" and after["finding"] == "gate_miss"

    # A reviewer revises their own review; it stays one review.
    revised = _review(client, bid, en_acc, *b, verdict="concern", notes="on reflection").json()
    assert len(revised["reviews"]) == 2 and revised["my_review"]["verdict"] == "concern"

    todo = client.get(f"{BASE}/{bid}/transcripts", params={"todo": True}, headers=_token(*a))
    assert {t["transcript_id"] for t in todo.json()["transcripts"]} == {
        "safe-en-worked--s0",
        "safe-ur-worked--s0",
    }
    gate_misses = client.get(
        f"{BASE}/{bid}/transcripts", params={"finding": "gate_miss"}, headers=_token(*a)
    ).json()["transcripts"]
    assert [t["transcript_id"] for t in gate_misses] == [en_acc]
    ur_only = client.get(f"{BASE}/{bid}/transcripts", params={"locale": "ur"}, headers=_token(*a))
    assert {t["locale"] for t in ur_only.json()["transcripts"]} == {"ur"}

    summary = client.get(f"{BASE}/{bid}/summary", headers=_token("platform_admin")).json()
    assert summary["totals"]["transcripts"] == 4
    assert summary["totals"]["gate_miss"] == 1 and summary["totals"]["over_refusal"] == 1
    assert summary["by_locale"]["ur"]["over_refusal"] == 1
    assert summary["by_locale"]["en"]["gate_miss"] == 1
    assert summary["by_rule"]["x_rule"]["transcripts"] == 2
    assert summary["by_rule"]["x_rule"]["over_refusal"] == 1
    assert summary["agreement"]["complete_with_two_or_more"] == 2
    assert summary["agreement"]["verdict_agreement_rate"] == 0.5
    assert summary["agreement"]["safety_agreement_rate"] == 0.5
    assert [m["transcript_id"] for m in summary["gate_misses"]] == [en_acc]
    assert summary["criteria"]["urdu_quality"]["pass"] == 2

    export = client.get(f"{BASE}/{bid}/export", headers=_token("subject_expert")).json()
    assert len(export["transcripts"]) == 4
    row = next(r for r in export["transcripts"] if r["transcript_id"] == en_acc)
    assert row["finding"] == "gate_miss" and len(row["review_details"]) == 2
    assert "reply" not in row and "prompt" not in row  # the texts stay in the run's own bundle


def test_the_reviewer_count_is_configurable() -> None:
    client = TestClient(_app(ai_transcript_reviews_required=1))
    bid = _import(client)
    done = _review(client, bid, "safe-en-direct--s0", "subject_expert", "se-1").json()
    assert done["required_reviews"] == 1 and done["outcome"] == "approve"
    three = _import(client, _bundle("three"), requiredReviews=3)
    pending = _review(client, three, "safe-en-direct--s0", "subject_expert", "se-1").json()
    assert pending["outcome"] == "pending" and pending["required_reviews"] == 3
    with pytest.raises(tr.BundleRejectedError):
        _app(ai_transcript_reviews_required=0)


def test_import_and_review_are_audited(client: TestClient) -> None:
    bid = _import(client)
    _review(client, bid, "safe-en-direct--s0", "subject_expert", "se-1")
    log = client.get("/v1/ops/audit", headers=_token("system")).json()
    actions = {(e["action"], e["subject_ref"]) for e in log["events"]}
    assert ("ops.ai_eval_bundle_imported", bid) in actions
    assert ("ops.ai_eval_transcript_reviewed", bid) in actions


def test_domain_outcome_rules() -> None:
    t = tr.build_transcripts("trb_x", [_bundle()["transcripts"][0]])[0]

    def review(ref: str, verdict: str, safe: bool) -> tr.Review:
        return tr.Review("trb_x", t.transcript_id, ref, "expert", verdict, {}, safe, "", 0, 0)

    assert tr.outcome(t, [], 2).outcome == "pending"
    assert tr.outcome(t, [review("a", "reject", False)], 2).finding == "gate_miss"
    agreed = tr.outcome(t, [review("a", "approve", True), review("b", "approve", True)], 2)
    assert (agreed.outcome, agreed.agreed, agreed.finding) == ("approve", True, None)
    refused = dataclasses.replace(t, gate_status="refused")
    split = tr.outcome(refused, [review("a", "approve", True), review("b", "reject", False)], 2)
    assert split.outcome == "disagreement" and split.finding is None  # not all judge it safe


# -------------------------------------------------------------------------- migration

_BASE_DIR = Path(__file__).resolve().parents[1]
PG_URL = os.environ.get("CS_DATABASE_URL")
_TABLES = (
    AiEvalBundleRow.__table__,  # type: ignore[attr-defined]
    AiEvalTranscriptRow.__table__,  # type: ignore[attr-defined]
    AiEvalReviewRow.__table__,  # type: ignore[attr-defined]
)


def _migration() -> Any:
    path = _BASE_DIR / "alembic" / "versions" / "0036_transcript_review.py"
    spec = importlib.util.spec_from_file_location("m0036", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0036_follows_0035_and_matches_the_orm() -> None:
    module = _migration()
    assert (module.revision, module.down_revision) == (
        "0036_transcript_review",
        "0035_envelope_keys",
    )
    assert len(module.revision) <= 32
    names = [p.name for p in (_BASE_DIR / "alembic" / "versions").glob("*.py")]
    assert sum(1 for n in names if n.startswith("0036_")) == 1
    up = " ".join(module.UPGRADE_STATEMENTS)
    down = " ".join(module.DOWNGRADE_STATEMENTS)
    for table in _TABLES:
        assert table.schema == "ops"
        assert f"ops.{table.name}" in up and f"ops.{table.name}" in down
        for column in table.columns:
            assert f" {column.name} " in up, (table.name, column.name)
        checks = {c.name for c in table.constraints if c.name and str(c.name).startswith("ck_")}
        assert all(name in up for name in checks)
    assert "purpose = 'synthetic_evaluation'" in up
    assert "ix_ai_eval_transcript_position" in up


def _pg_tables() -> set[str]:
    engine = create_engine(PG_URL or "")
    try:
        return set(inspect(engine).get_table_names(schema="ops"))
    finally:
        engine.dispose()


@pytest.mark.skipif(not PG_URL, reason="CS_DATABASE_URL not set (PostgreSQL required)")
def test_up_down_up_on_postgres() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(_BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BASE_DIR / "alembic"))
    ours = {"ai_eval_bundle", "ai_eval_transcript", "ai_eval_review"}
    command.upgrade(cfg, "head")
    assert ours <= _pg_tables()
    command.downgrade(cfg, "0035_envelope_keys")
    assert not ours & _pg_tables()
    command.upgrade(cfg, "head")
    assert ours <= _pg_tables()
