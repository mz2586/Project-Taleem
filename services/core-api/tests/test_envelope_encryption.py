"""Envelope encryption of sensitive learner fields at rest, blind indexes, and crypto-shred.

Master scope package 8 (``auth/envelope.py``, alembic 0035). Synthetic data only. Proves:

- the KEK port: the local provider wraps/unwraps with AES-256-GCM, binds the wrap to the key id
  and subject, and production refuses the development KEK exactly as it refuses development seeds;
- the ciphertext format (``ev1:<key id>:<nonce>:<ct>``) and its row binding: a ciphertext moved
  to another row, column or table, or tampered with, does not open;
- every in-scope column holds ciphertext in the database while the API behaves exactly as before
  (guardian sign-in by email through the blind index, learner sign-in by name, safeguarding lead
  triage, homework), and the guardian's export returns plaintext to that guardian only;
- crypto-shred: after a learner's erasure, a copy of their ciphertext (as a backup would hold it)
  no longer decrypts, another learner's still does, and a *retained* safeguarding record stays
  readable (re-sealed under the tombstone's key) while its pre-erasure copy does not;
- the backfill is idempotent, resumable and reversible, and the application reads a part-backfilled
  database (legacy plaintext rows) correctly.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from taleem_core.auth import envelope
from taleem_core.auth.envelope import (
    BLIND_INDEX_SUBJECT,
    DEV_DATA_KEK_HEX,
    DEV_DATA_KEK_ID,
    DataKeyMissingError,
    EnvelopeError,
    FieldCipher,
    KekConfigurationError,
    LocalKekProvider,
    Sealed,
    build_kek_provider,
    field_cipher,
    install_field_cipher,
    is_blind_index,
    is_sealed,
)
from taleem_core.contexts.identity.adapters.persistence.data_keys import SqlDataKeyStore
from taleem_core.contexts.identity.adapters.persistence.models import (
    DataKeyRow,
    GuardianRow,
    LearnerRow,
)
from taleem_core.contexts.safeguarding.adapters.persistence.models import (
    ConcernEvidenceRow,
    ConcernNoteRow,
    ConcernRow,
)
from taleem_core.contexts.school.adapters.persistence.base import school_engine_sharing
from taleem_core.contexts.school.adapters.persistence.models import SubmissionRow
from taleem_core.contexts.school.adapters.persistence.uow import SqlSchoolUnitOfWork
from taleem_core.contexts.school.domain.model import (
    Submission,
    SubmissionSource,
    SubmissionStatus,
)
from taleem_core.main import create_app
from taleem_core.platform.config import (
    Environment,
    InsecureConfigurationError,
    Settings,
    _assert_production_safe,
)
from taleem_core.tools import envelope_backfill

from .test_privacy import _PIN, _family

REAL_KEK = "5a" * 32
_FAST_KDF = 1_000
_HOMEWORK = "my brother helps me with fractions after school"
_CHILD_WORDS = "a synthetic worry about the walk home"


@pytest.fixture(autouse=True)
def _fresh_cipher() -> Any:
    """Each test builds its own app (and so installs its own cipher); never leak one across."""
    install_field_cipher(None)
    yield
    install_field_cipher(None)


def _app() -> FastAPI:
    return create_app(Settings(database_url="", kdf_iterations=_FAST_KDF))


# ----------------------------------------------------------------------------------- KEK port


def test_local_kek_wraps_and_binds_the_context() -> None:
    kek = LocalKekProvider.from_hex("k1", REAL_KEK)
    dek = bytes(range(32))
    wrapped = kek.wrap(dek, b"ctx-a")
    assert dek not in wrapped and len(wrapped) == 12 + 32 + 16
    assert kek.unwrap(wrapped, b"ctx-a") == dek
    with pytest.raises(EnvelopeError):
        kek.unwrap(wrapped, b"ctx-b")  # moved to another key id / subject
    with pytest.raises(EnvelopeError):
        LocalKekProvider.from_hex("k1", "6b" * 32).unwrap(wrapped, b"ctx-a")  # another KEK
    with pytest.raises(KekConfigurationError):
        LocalKekProvider.from_hex("k1", "ab" * 16)  # 16 bytes is not AES-256


def test_development_kek_outside_production_only() -> None:
    dev = build_kek_provider(backend="local", production=False)
    assert dev.kek_id == DEV_DATA_KEK_ID
    real = build_kek_provider(backend="local", kek_hex=REAL_KEK, kek_id="kek-2026", production=True)
    assert real.kek_id == "kek-2026"
    for hexkey, kid in (("", ""), (DEV_DATA_KEK_HEX, "prod-1"), (REAL_KEK, "dev-anything")):
        with pytest.raises(KekConfigurationError, match="production"):
            build_kek_provider(backend="local", kek_hex=hexkey, kek_id=kid, production=True)


def test_kms_backend_needs_an_injected_provider_and_unknown_backends_fail() -> None:
    with pytest.raises(KekConfigurationError, match="no KEK provider is wired"):
        build_kek_provider(backend="kms", production=True)
    fake = LocalKekProvider.from_hex("kms-fake", REAL_KEK)
    assert build_kek_provider(backend="kms", production=True, injected=fake) is fake
    with pytest.raises(KekConfigurationError, match="unknown"):
        build_kek_provider(backend="vault-x", production=False)


def _prod(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": Environment.PRODUCTION,
        "jwt_signing_seed_hex": "22" * 32,
        "database_url": "postgresql+psycopg://taleem@db.internal/taleem?sslmode=verify-full",
        "offline_signing_seed_hex": "11" * 32,
        "data_kek_hex": REAL_KEK,
        "data_kek_id": "kek-2026-12",
    }
    return Settings(**{**base, **overrides})  # type: ignore[arg-type]


def test_production_refuses_the_development_kek_at_boot() -> None:
    _assert_production_safe(_prod())  # a real KEK boots
    refused = (
        {"data_kek_hex": ""},
        {"data_kek_hex": DEV_DATA_KEK_HEX},
        {"data_kek_id": "dev-data-kek-1"},
        {"data_kek_hex": "ab" * 16},
        {"data_kek_hex": "22" * 32},  # equal to the token signing seed: no key separation
        {"data_kek_backend": "vault-x"},
    )
    for overrides in refused:
        with pytest.raises(InsecureConfigurationError, match="TALEEM_DATA_KEK"):
            _assert_production_safe(_prod(**overrides))
    _assert_production_safe(_prod(data_kek_backend="kms", data_kek_hex=""))  # provider injected
    with pytest.raises(KekConfigurationError):
        create_app(_prod(database_url="", data_kek_hex=""))  # fails closed, not dev-encrypted


def test_the_kek_is_a_secret_setting(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    from taleem_core.platform.config import SECRET_SETTINGS

    assert "TALEEM_DATA_KEK" in SECRET_SETTINGS
    path = tmp_path / "kek"
    path.write_text(REAL_KEK + "\n", encoding="utf-8")
    monkeypatch.delenv("TALEEM_DATA_KEK", raising=False)
    monkeypatch.setenv("TALEEM_DATA_KEK_FILE", str(path))
    settings = Settings()
    assert settings.data_kek_hex == REAL_KEK and REAL_KEK not in repr(settings)


def test_an_injected_kms_provider_is_used_by_the_app() -> None:
    fake = LocalKekProvider.from_hex("kms-fake-1", REAL_KEK)
    app = create_app(
        Settings(database_url="", kdf_iterations=_FAST_KDF, data_kek_backend="kms"),
        kek_provider=fake,
    )
    _family(TestClient(app), "Zara")
    with app.state.identity_session_factory() as s:
        assert set(s.scalars(select(DataKeyRow.kek_id)).all()) == {"kms-fake-1"}


# ------------------------------------------------------------------------- ciphertext format


def test_ciphertext_format_and_row_binding() -> None:
    app = _app()
    cipher = field_cipher()
    with app.state.identity_session_factory() as s:
        sealed = cipher.seal(
            s, subject_ref="stu_a", table="t.x", column="c", row_id="r1", plaintext="ذہین بچہ"
        )
        version, key_id, nonce, ct = sealed.split(":")
        assert version == "ev1" and len(key_id) == 32 and is_sealed(sealed)
        parsed = Sealed.parse(sealed)
        assert parsed is not None and len(parsed.nonce) == 12
        assert cipher.open(s, table="t.x", column="c", row_id="r1", stored=sealed) == "ذہین بچہ"
        # The same plaintext seals differently every time (random nonce).
        again = cipher.seal(
            s, subject_ref="stu_a", table="t.x", column="c", row_id="r1", plaintext="ذہین بچہ"
        )
        assert again != sealed
        for table, column, row in (("t.x", "c", "r2"), ("t.x", "d", "r1"), ("t.y", "c", "r1")):
            with pytest.raises(EnvelopeError) as caught:
                cipher.open(s, table=table, column=column, row_id=row, stored=sealed)
            assert "ذہین" not in str(caught.value)  # errors never carry plaintext
        flipped = sealed[:-2] + ("A" if sealed[-2] != "A" else "B") + sealed[-1]
        with pytest.raises(EnvelopeError):
            cipher.open(s, table="t.x", column="c", row_id="r1", stored=flipped)
        # Not in the envelope format: a legacy plaintext value passes through unchanged.
        assert cipher.open(s, table="t.x", column="c", row_id="r1", stored="plain") == "plain"
        assert (
            cipher.seal(s, subject_ref="stu_a", table="t", column="c", row_id="r", plaintext="")
            == ""
        )
        # A wrapped key moved onto another subject does not unwrap.
        row = s.scalars(select(DataKeyRow).where(DataKeyRow.subject_ref == "stu_a")).one()
        s.add(
            DataKeyRow(
                key_id=uuid.uuid4().hex,
                subject_ref="stu_b",
                kek_id=row.kek_id,
                wrapped_key=row.wrapped_key,
                created_at=1.0,
            )
        )
        s.flush()
        s.info.clear()
        moved = s.scalars(select(DataKeyRow).where(DataKeyRow.subject_ref == "stu_b")).one()
        forged = Sealed(moved.key_id, parsed.nonce, parsed.ciphertext).encode()
        with pytest.raises(EnvelopeError):
            cipher.open(s, table="t.x", column="c", row_id="r1", stored=forged)
        s.rollback()


def test_a_data_key_from_another_kek_is_refused() -> None:
    app = _app()
    with app.state.identity_session_factory() as s:
        sealed = field_cipher().seal(
            s, subject_ref="stu_k", table="t", column="c", row_id="r", plaintext="x"
        )
        s.commit()
    other = FieldCipher(LocalKekProvider.from_hex("other-kek", REAL_KEK), SqlDataKeyStore())
    with app.state.identity_session_factory() as s, pytest.raises(EnvelopeError, match="KEK"):
        other.open(s, table="t", column="c", row_id="r", stored=sealed)


# ------------------------------------------------------------------- the fields, end to end


def _register(client: TestClient, email: str, name: str = "Guardian Name") -> dict[str, Any]:
    reg = client.post(
        "/v1/identity/guardians",
        json={"email": email, "passphrase": "a-guardian-passphrase", "displayName": name},
    )
    assert reg.status_code == 201, reg.text
    return dict(reg.json())


def _submit(app: FastAPI, ref: str, words: str, feedback: str = "") -> str:
    sub_id = f"sub_{uuid.uuid4().hex[:20]}"
    with SqlSchoolUnitOfWork(app.state.school_session_factory) as uow:
        uow.submissions.add(
            Submission(
                submission_id=sub_id,
                organization_id="",
                class_id=None,
                assignment_id=None,
                objective_code="OBJ-1",
                item_ref=f"hw-{uuid.uuid4().hex[:6]}",
                student_ref=ref,
                text=words,
                status=SubmissionStatus.SUBMITTED,
                submitted_at=1.0,
                created_at=1.0,
                feedback=feedback,
                source=SubmissionSource.SELF_PACED,
            )
        )
        uow.commit()
    return sub_id


def test_identity_fields_are_sealed_and_sign_in_still_works() -> None:
    app = _app()
    client = TestClient(app)
    email = f"{uuid.uuid4().hex[:8]}@example.com"
    _register(client, email, "Synthetic Parent")
    with app.state.identity_session_factory() as s:
        row = s.scalars(select(GuardianRow)).one()
        assert is_sealed(row.email) and is_sealed(row.display_name)
        assert email not in row.email and "Synthetic" not in row.display_name
        assert is_blind_index(row.email_bidx)
    signin = client.post(
        "/v1/identity/guardians:signin",
        json={"email": email, "passphrase": "a-guardian-passphrase"},
    )
    assert signin.status_code == 200, signin.text
    # The blind index enforces uniqueness: a second registration for the address is refused.
    dup = client.post(
        "/v1/identity/guardians",
        json={"email": email, "passphrase": "another-passphrase-1", "displayName": "X"},
    )
    assert dup.status_code == 409, dup.text

    fam = _family(client, "Ayesha Khan")  # registers, enrols, consents and signs the learner in
    me = client.get("/v1/identity/me", headers=fam["auth"]).json()
    assert "Ayesha Khan" in str(me)
    with app.state.identity_session_factory() as s:
        learner = s.get(LearnerRow, fam["ref"])
        assert learner is not None and is_sealed(learner.display_name)
        assert "Ayesha" not in learner.display_name and is_blind_index(learner.roster_key)
    # The per-family name rule still holds (case- and space-insensitively) through the HMAC.
    again = client.post(
        "/v1/identity/learners",
        json={"displayName": "ayesha  khan", "pin": _PIN, "gradeLevel": 4},
        headers=fam["auth"],
    )
    assert [e["code"] for e in again.json()["errors"]] == ["DUPLICATE_LEARNER_NAME"], again.text


def test_homework_and_safeguarding_text_are_sealed_and_read_back() -> None:
    app = _app()
    client = TestClient(app)
    fam = _family(client, "Hina")
    ref = fam["ref"]
    sub_id = _submit(app, ref, _HOMEWORK, feedback="well reasoned")
    raised = client.post(
        "/v1/safeguarding/concerns",
        json={"category": "felt_unsafe", "text": _CHILD_WORDS},
        headers=fam["learner_auth"],
    )
    assert raised.status_code == 201, raised.text
    with app.state.school_session_factory() as s:
        row = s.get(SubmissionRow, sub_id)
        assert row is not None and is_sealed(row.text) and is_sealed(row.feedback)
        assert "fractions" not in row.text
    with SqlSchoolUnitOfWork(app.state.school_session_factory) as uow:
        sub = uow.submissions.by_id(sub_id)
        assert sub is not None and sub.text == _HOMEWORK and sub.feedback == "well reasoned"
    with app.state.safeguarding_session_factory() as s:
        concern = s.scalars(select(ConcernRow).where(ConcernRow.subject_ref == ref)).one()
        assert is_sealed(concern.free_text) and "worry" not in str(concern.free_text)
    # The guardian's export opens the homework for the guardian (the child's own concern stays
    # withheld from the guardian, exactly as before).
    exported = client.get(f"/v1/privacy/learners/{ref}/export", headers=fam["auth"]).json()
    texts = [s["text"] for s in exported["sections"]["school"]["submissions"]]
    assert texts == [_HOMEWORK]
    assert exported["sections"]["identity"]["learner_account"]["display_name"] == "Hina"
    assert "roster_key" not in exported["sections"]["identity"]["learner_account"]
    assert _CHILD_WORDS not in str(exported)
    other = _family(client, "Omar")
    assert (
        client.get(f"/v1/privacy/learners/{ref}/export", headers=other["auth"]).status_code == 404
    )


def test_safeguarding_notes_and_evidence_round_trip() -> None:
    from taleem_core.contexts.safeguarding.adapters.persistence.uow import (
        SqlSafeguardingUnitOfWork,
    )
    from taleem_core.contexts.safeguarding.domain.model import ConcernEvidence, Note, text_digest

    app = _app()
    fam = _family(TestClient(app), "Sana")
    client = TestClient(app)
    raised = client.post(
        "/v1/safeguarding/concerns",
        json={"category": "felt_unsafe", "text": _CHILD_WORDS},
        headers=fam["learner_auth"],
    )
    assert raised.status_code == 201, raised.text
    with app.state.safeguarding_session_factory() as s:
        concern_id = s.scalars(
            select(ConcernRow.concern_id).where(ConcernRow.subject_ref == fam["ref"])
        ).one()
    with SqlSafeguardingUnitOfWork(app.state.safeguarding_session_factory) as uow:
        uow.notes.add(Note("note_1", concern_id, "lead-1", "called the school", 5.0))
        uow.evidence.add(
            ConcernEvidence(
                concern_id=concern_id,
                submission_id="sub_x",
                text=_HOMEWORK,
                attempt=1,
                submitted_at=1.0,
                item_ref="hw-1",
                objective_code="OBJ",
                text_sha256=text_digest(_HOMEWORK),
                created_at=2.0,
            )
        )
        uow.commit()
    with app.state.safeguarding_session_factory() as s:
        assert is_sealed(s.get(ConcernNoteRow, "note_1").body)  # type: ignore[union-attr]
        assert is_sealed(s.get(ConcernEvidenceRow, concern_id).text)  # type: ignore[union-attr]
    with SqlSafeguardingUnitOfWork(app.state.safeguarding_session_factory) as uow:
        assert [n.body for n in uow.notes.for_concern(concern_id)] == ["called the school"]
        snap = uow.evidence.for_concern(concern_id)
        assert snap is not None and snap.text == _HOMEWORK
        assert snap.text_sha256 == text_digest(_HOMEWORK)


# ---------------------------------------------------------------------------- crypto-shred


def _erase(client: TestClient, fam: dict[str, Any]) -> dict[str, Any]:
    ref = fam["ref"]
    req = client.post(f"/v1/privacy/learners/{ref}/erasure-requests", headers=fam["auth"])
    assert req.status_code == 202, req.text
    done = client.post(
        f"/v1/privacy/learners/{ref}/erasure:confirm",
        json={"confirmationToken": req.json()["confirmation_token"]},
        headers=fam["auth"],
    )
    assert done.status_code == 200, done.text
    return dict(done.json())


def _backup(app: FastAPI, ref: str) -> dict[str, tuple[str, str, str, str]]:
    """The learner's ciphertexts as a database backup would hold them (no key rows)."""
    out: dict[str, tuple[str, str, str, str]] = {}
    with app.state.identity_session_factory() as s:
        row = s.get(LearnerRow, ref)
        assert row is not None
        out["name"] = ("identity.learner_account", "display_name", ref, row.display_name)
    with app.state.school_session_factory() as s:
        sub = s.scalars(select(SubmissionRow).where(SubmissionRow.student_ref == ref)).one()
        out["homework"] = ("school.submission", "text", sub.submission_id, sub.text)
    with app.state.safeguarding_session_factory() as s:
        concern = s.scalars(
            select(ConcernRow).where(
                ConcernRow.subject_ref == ref, ConcernRow.raised_by_role == "student"
            )
        ).one()
        assert concern.free_text is not None
        out["concern"] = (
            "safeguarding.concern",
            "free_text",
            concern.concern_id,
            concern.free_text,
        )
    return out


def _open(app: FastAPI, item: tuple[str, str, str, str]) -> str:
    table, column, row_id, stored = item
    with app.state.identity_session_factory() as s:
        return field_cipher().open(s, table=table, column=column, row_id=row_id, stored=stored)


@pytest.mark.parametrize("mode", ["retain_pseudonymised", "erase"])
def test_erasure_crypto_shreds_the_learner_and_spares_everyone_else(
    mode: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("TALEEM_PRIVACY_SAFEGUARDING_CONCERNS", mode)
    app = _app()
    client = TestClient(app)
    erased, kept = _family(client, "Ayesha"), _family(client, "Bilal")
    for fam, words in ((erased, "erased child's words"), (kept, "kept child's words")):
        _submit(app, fam["ref"], f"{words}: {_HOMEWORK}")
        assert (
            client.post(
                "/v1/safeguarding/concerns",
                json={"category": "felt_unsafe", "text": f"{words}: {_CHILD_WORDS}"},
                headers=fam["learner_auth"],
            ).status_code
            == 201
        )
    backup_erased, backup_kept = _backup(app, erased["ref"]), _backup(app, kept["ref"])
    assert _open(app, backup_erased["homework"]).startswith("erased child's words")

    caplog.set_level(logging.DEBUG)
    receipt = _erase(client, erased)
    assert receipt["erased"]["identity"]["data_key"] == 1

    # The erased learner's key is gone: their backed-up ciphertext is unrecoverable ...
    with app.state.identity_session_factory() as s:
        assert s.scalar(select(DataKeyRow).where(DataKeyRow.subject_ref == erased["ref"])) is None
    for item in backup_erased.values():
        with pytest.raises(DataKeyMissingError):
            _open(app, item)
    # ... while every other learner's data still decrypts.
    assert _open(app, backup_kept["name"]) == "Bilal"
    assert _open(app, backup_kept["homework"]).startswith("kept child's words")
    assert _open(app, backup_kept["concern"]).startswith("kept child's words")

    tomb = receipt["tombstone_ref"]
    with app.state.safeguarding_session_factory() as s:
        retained = s.scalars(select(ConcernRow).where(ConcernRow.subject_ref == tomb)).all()
    if mode == "retain_pseudonymised":
        # The retained record of the disclosure is still readable by a safeguarding lead: it was
        # re-sealed under the tombstone's own key before the learner's key was shredded.
        assert len(retained) == 1
        free_text = retained[0].free_text
        assert is_sealed(free_text) and free_text != backup_erased["concern"][3]
        reopened = _open(
            app, ("safeguarding.concern", "free_text", retained[0].concern_id, str(free_text))
        )
        assert reopened == f"erased child's words: {_CHILD_WORDS}"
    else:
        assert retained == []
    # Nothing logged a plaintext or key material.
    logged = caplog.text
    for secret in (_HOMEWORK, _CHILD_WORDS, "Ayesha", DEV_DATA_KEK_HEX):
        assert secret not in logged


def test_the_blind_index_key_is_never_shredded() -> None:
    app = _app()
    with app.state.identity_session_factory() as s:
        for subject in (BLIND_INDEX_SUBJECT, ""):
            with pytest.raises(ValueError):
                field_cipher().shred(s, subject)


# -------------------------------------------------------------------------------- backfill


def _legacy_rows(app: FastAPI) -> dict[str, str]:
    """Plaintext rows as a database migrated before 0035 holds them (Core inserts, no cipher)."""
    tag = uuid.uuid4().hex[:8]
    g, ref, cid = f"grd_{tag}", f"stu_{tag}", f"sgc_{tag}"
    with app.state.identity_session_factory() as s, s.begin():
        s.execute(
            insert(GuardianRow.__table__).values(
                guardian_ref=g,
                email=f"legacy-{tag}@example.com",
                email_bidx=None,
                passphrase_hash="x",  # noqa: S106 (synthetic fixture row)
                display_name="Legacy Parent",
                family_code=f"F{tag}",
                locale="en",
                status="active",
                failed_attempts=0,
                created_at=1.0,
                version=1,
                recovery_failed_attempts=0,
                cohort="",
            )
        )
        s.execute(
            insert(LearnerRow.__table__).values(
                student_ref=ref,
                guardian_ref=g,
                display_name="Legacy Child",
                roster_key="legacychild",
                pin_hash="x",
                grade_band="middle",
                grade_level=4,
                locale="en",
                status="active",
                failed_attempts=0,
                created_at=1.0,
                known_devices=[],
                version=1,
                cohort="",
            )
        )
    with app.state.school_session_factory() as s, s.begin():
        s.execute(
            insert(SubmissionRow.__table__).values(
                submission_id=f"sub_{tag}",
                organization_id="",
                class_id=None,
                assignment_id=None,
                objective_code="OBJ",
                item_ref="hw-1",
                student_ref=ref,
                text=_HOMEWORK,
                status="submitted",
                attempt=1,
                feedback="",
                submitted_at=1.0,
                created_at=1.0,
                version=1,
                source="self_paced",
            )
        )
    with app.state.safeguarding_session_factory() as s, s.begin():
        s.execute(
            insert(ConcernRow.__table__).values(
                concern_id=cid,
                subject_ref=ref,
                raised_by_ref=ref,
                raised_by_role="student",
                category="felt_unsafe",
                priority="T2",
                free_text=_CHILD_WORDS,
                context_screen="",
                status="open",
                created_at=1.0,
                version=1,
            )
        )
        s.execute(
            insert(ConcernNoteRow.__table__).values(
                note_id=f"note_{tag}",
                concern_id=cid,
                author_ref="lead",
                body="a note",
                created_at=2.0,
            )
        )
        s.execute(
            insert(ConcernEvidenceRow.__table__).values(
                concern_id=cid,
                submission_id=f"sub_{tag}",
                text=_HOMEWORK,
                attempt=1,
                submitted_at=1.0,
                item_ref="hw-1",
                objective_code="OBJ",
                text_sha256="0" * 64,
                created_at=2.0,
            )
        )
    return {"guardian": g, "learner": ref, "email": f"legacy-{tag}@example.com", "concern": cid}


def _all(app: FastAPI) -> Session:
    """A session over identity, school and safeguarding together (as the backfill tool opens)."""
    engine = school_engine_sharing(app.state.safeguarding_session_factory.kw["bind"])
    return Session(bind=engine)


def _sealed_counts(app: FastAPI) -> int:
    with _all(app) as s:
        return envelope_backfill.count_sealed(s)


def test_backfill_is_idempotent_resumable_and_reversible() -> None:
    from taleem_core.contexts.identity.adapters.persistence.uow import SqlIdentityUnitOfWork

    app = _app()
    legacy = _legacy_rows(app)
    cipher = field_cipher()

    # Before the backfill the app reads the plaintext rows, and finds the guardian by email.
    with SqlIdentityUnitOfWork(app.state.identity_session_factory) as uow:
        found = uow.guardians.by_email(legacy["email"])
        assert found is not None and found.display_name == "Legacy Parent"
    assert _sealed_counts(app) == 0

    # An interrupted run (one batch of one row), then a resumed one, then a no-op.
    with _all(app) as s:
        first = envelope_backfill.backfill(s, cipher, batch_size=1, commit=True, max_batches=1)
    assert sum(first.values()) == 1
    with SqlIdentityUnitOfWork(app.state.identity_session_factory) as uow:  # mixed state reads
        assert uow.guardians.by_email(legacy["email"]) is not None
        assert [lr.display_name for lr in uow.learners.for_guardian(legacy["guardian"])] == [
            "Legacy Child"
        ]
    with _all(app) as s:
        rest = envelope_backfill.backfill(s, cipher, batch_size=2, commit=True)
    assert sum(rest.values()) == 5  # learner, submission, concern, note, evidence
    with _all(app) as s:
        assert sum(envelope_backfill.backfill(s, cipher, commit=True).values()) == 0
    assert _sealed_counts(app) == 7  # email, guardian name, learner name, text, free text, ...

    with app.state.identity_session_factory() as s:
        g = s.get(GuardianRow, legacy["guardian"])
        learner = s.get(LearnerRow, legacy["learner"])
        assert g is not None and learner is not None
        assert is_sealed(g.email) and is_blind_index(g.email_bidx)
        assert is_sealed(learner.display_name) and is_blind_index(learner.roster_key)
    with SqlIdentityUnitOfWork(app.state.identity_session_factory) as uow:
        found = uow.guardians.by_email(legacy["email"])
        assert found is not None and found.email == legacy["email"]
    with SqlSchoolUnitOfWork(app.state.school_session_factory) as uow:
        assert [x.text for x in uow.submissions.for_student(legacy["learner"])] == [_HOMEWORK]

    # Reverse (the downgrade's path): plaintext back, indexes reverted.
    with _all(app) as s:
        envelope_backfill.reverse(s, cipher, commit=True)
    assert _sealed_counts(app) == 0
    with app.state.identity_session_factory() as s:
        g = s.get(GuardianRow, legacy["guardian"])
        learner = s.get(LearnerRow, legacy["learner"])
        assert g is not None and g.email == legacy["email"] and g.email_bidx is None
        assert learner is not None and learner.roster_key == "legacychild"
    with _all(app) as s:
        concern = s.get(ConcernRow, legacy["concern"])
        assert concern is not None and concern.free_text == _CHILD_WORDS


def test_backfill_reverse_refuses_a_shredded_value() -> None:
    app = _app()
    legacy = _legacy_rows(app)
    cipher = field_cipher()
    with _all(app) as s:
        envelope_backfill.backfill(s, cipher, commit=True)
    with app.state.identity_session_factory() as s, s.begin():
        cipher.shred(s, legacy["learner"])
    with (
        _all(app) as s,
        pytest.raises(DataKeyMissingError),
    ):
        envelope_backfill.reverse(s, cipher, commit=False)


def test_the_process_cipher_defaults_to_the_environment() -> None:
    install_field_cipher(None)
    assert field_cipher().kek_id == DEV_DATA_KEK_ID
    assert envelope.field_cipher() is field_cipher()
