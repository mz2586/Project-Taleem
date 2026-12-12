"""Downloadable curriculum packages (pack, grade, subject, locale) — ``/v1/offline/curriculum``.

Pure domain: deterministic document hash, delta correctness (added / changed / removed and the
bytes to fetch), package-key validation. Service (fakes): drafts never appear, flagged / pending /
wrong-kind / unregistered media are excluded and counted, releases only advance when content
changes, signatures verify and bind package id + release + hash. Composed app (SQLite): a real
published lesson with registered diagram + Urdu audio, a draft beside it, a diagram flagged after
publication, the delta that removes it, signature verification with the served public key, chunked
media (``offset``/``length`` and ``Range``), and the access rules.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Iterable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.curriculum_studio.adapters.persistence import (
    studio_audio_resolver,
    studio_visual_resolver,
)
from taleem_core.contexts.curriculum_studio.adapters.persistence import unit_of_work as cs_uow
from taleem_core.contexts.curriculum_studio.adapters.persistence.models import MediaAssetRow
from taleem_core.contexts.curriculum_studio.application.service import CurriculumStudioService
from taleem_core.contexts.curriculum_studio.domain.content import Locale, MediaRef
from taleem_core.contexts.curriculum_studio.domain.lesson import Lesson
from taleem_core.contexts.curriculum_studio.domain.workflow import ReviewAction
from taleem_core.contexts.learning.adapters.package_signer import Ed25519PackageSigner
from taleem_core.contexts.offline_packages.application import (
    CurriculumPackageService,
    InMemoryReleaseLedger,
    MediaAsset,
    PublishedLesson,
)
from taleem_core.contexts.offline_packages.domain import (
    InvalidPackageKeyError,
    LessonEntry,
    MediaEntry,
    PackageKey,
    Release,
    compute_delta,
    document_hash,
    entry_index,
    package_document,
    signing_payload,
)
from taleem_core.main import create_app
from taleem_core.platform import ed25519
from taleem_core.platform.config import DEFAULT_OFFLINE_SIGNING_SEED, Settings
from taleem_core.vertical_slice.fractions_lesson import LESSON_KEY, build_fractions_lesson

_SECRET = "dev-only-not-secret"  # noqa: S105 (local-env dev secret)
_REVIEW_ROLES = [
    "subject_expert",
    "instructional_designer",
    "a11y_specialist",
    "language_editor",
    "safety_officer",
]
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle r="4"/></svg>'
SVG2 = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="4"/></svg>'
SVG_DRAFT = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><circle r="2"/></svg>'
MP3 = b"ID3" + bytes(range(256)) * 4
ALT = {"ur": "ایک دائرہ", "en": "A circle"}


# ------------------------------------------------------------------------------ pure domain


def _lesson(lesson_id: str, chash: str = "a" * 64, size: int = 100) -> LessonEntry:
    return LessonEntry(lesson_id, f"pkg/{lesson_id}", chash, size, "OBJ-1", 1)


def _media(asset_id: str, sha: str = "b" * 64, size: int = 50, kind: str = "svg") -> MediaEntry:
    role = "explanation_audio" if kind == "audio" else "diagram"
    return MediaEntry(asset_id, kind, role, "image/svg+xml", sha, size, "alt", ("L1",))


def test_document_hash_is_order_independent_and_content_sensitive() -> None:
    key = PackageKey("pk-ncp", "G4", "math", "ur")
    a = package_document(key, [_lesson("L1"), _lesson("L2")], [_media("m1")])
    b = package_document(key, [_lesson("L2"), _lesson("L1")], [_media("m1")])
    assert document_hash(a) == document_hash(b)
    changed = package_document(key, [_lesson("L1", "c" * 64), _lesson("L2")], [_media("m1")])
    assert document_hash(changed) != document_hash(a)
    other_locale = package_document(PackageKey("pk-ncp", "G4", "math", "en"), [], [])
    assert document_hash(other_locale) != document_hash(package_document(key, [], []))


def test_delta_lists_added_changed_removed_and_bytes_to_fetch() -> None:
    old = Release("p", 1, "h1", entry_index([_lesson("L1"), _lesson("L2")], [_media("m1")]))
    current = entry_index(
        [_lesson("L1"), _lesson("L2", "c" * 64, 300), _lesson("L3", size=70)],
        [_media("m2", size=9)],
    )
    delta = compute_delta(old, current)
    assert delta.added == ("lesson:L3", "media:m2")
    assert delta.changed == ("lesson:L2",)
    assert delta.removed == ("media:m1",)
    assert delta.bytes == 300 + 70 + 9
    assert compute_delta(Release("p", 2, "h2", current), current).empty


def test_media_metadata_change_is_a_change_even_with_the_same_bytes() -> None:
    before = entry_index([], [_media("m1")])
    relabelled = MediaEntry("m1", "svg", "diagram", "image/svg+xml", "b" * 64, 50, "new", ("L1",))
    assert compute_delta(Release("p", 1, "h", before), entry_index([], [relabelled])).changed == (
        "media:m1",
    )


@pytest.mark.parametrize(
    "parts",
    [
        ("pk/ncp", "G4", "math", "ur"),
        ("pk-ncp", "G4\nx", "math", "ur"),
        ("pk-ncp", "G4", "", "ur"),
        ("pk-ncp", "G4", "math", "URDU"),
        ("pk-ncp", "G4", "math", "ur\n"),
    ],
)
def test_package_keys_cannot_smuggle_separators(parts: tuple[str, str, str, str]) -> None:
    with pytest.raises(InvalidPackageKeyError):
        PackageKey(*parts)


def test_package_ids_are_namespaced_and_cohort_separated() -> None:
    assert PackageKey("pk-ncp", "G4", "math", "ur").package_id == "cpkg/pk-ncp/G4/math/ur"
    assert PackageKey("pk-ncp", "G4", "math", "ur", "demo").package_id.endswith("~demo")


# ------------------------------------------------------------------------- service (fakes)


class FakeSource:
    def __init__(self, lessons: list[PublishedLesson], assets: dict[str, MediaAsset]) -> None:
        self.lessons = lessons
        self.assets = assets
        self.blobs: dict[str, bytes] = {}

    def published_lessons(self) -> list[PublishedLesson]:
        return list(self.lessons)

    def media_assets(self, refs: Iterable[str]) -> dict[str, MediaAsset]:
        return {r: self.assets[r] for r in refs if r in self.assets}

    def media_content(self, asset_id: str) -> tuple[str, bytes] | None:
        for a in self.assets.values():
            if a.asset_id == asset_id and a.scan_status == "clean":
                return a.mime, self.blobs.get(asset_id, b"")
        return None

    def subject_titles(self) -> dict[str, dict[str, str]]:
        return {"math": {"en": "Mathematics", "ur": "ریاضی"}}


def _asset(asset_id: str, kind: str = "diagram", status: str = "clean") -> MediaAsset:
    mime = "audio/mpeg" if kind == "audio" else "image/svg+xml"
    return MediaAsset(asset_id, kind, mime, asset_id * 8, 10, status, {"ur": "متن", "en": "text"})


def _service(source: FakeSource, manifests: list[dict[str, object]]) -> CurriculumPackageService:
    signer = Ed25519PackageSigner(DEFAULT_OFFLINE_SIGNING_SEED, "dev-ed25519-1")
    return CurriculumPackageService(
        source, lambda: manifests, InMemoryReleaseLedger(), lambda: 1.0, signer=signer
    )


def _pin(lesson_id: str, chash: str = "c" * 64) -> dict[str, object]:
    return {
        "lesson_id": lesson_id,
        "package_id": f"pkg/{lesson_id}",
        "content_hash": chash,
        "total_bytes": 1000,
        "objective_code": "OBJ",
        "lesson_version": 1,
    }


def _published(lesson_id: str, **over: Any) -> PublishedLesson:
    fields: dict[str, Any] = {
        "lesson_id": lesson_id,
        "pack": "pk-ncp",
        "grade": "G4",
        "subject": "math",
        "locales": ("ur", "en"),
        "visual_refs": (),
        "audio_refs": {},
    }
    fields.update(over)
    return PublishedLesson(**fields)


def test_only_clean_media_of_the_right_kind_ships_and_the_rest_is_counted() -> None:
    lesson = _published(
        "L1",
        visual_refs=("clean", "flagged", "pending", "audio-as-diagram", "unregistered"),
        audio_refs={"ur": "voice-ur", "en": "voice-en"},
    )
    source = FakeSource(
        [lesson],
        {
            "clean": _asset("clean"),
            "flagged": _asset("flagged", status="flagged"),
            "pending": _asset("pending", status="pending"),
            "audio-as-diagram": _asset("wrongkind", kind="audio"),
            "voice-ur": _asset("voiceur", kind="audio"),
            "voice-en": _asset("voiceen", kind="audio"),
        },
    )
    m = _service(source, [_pin("L1")]).manifest("pk-ncp", "G4", "math", "ur")
    assert m is not None
    shipped = {e.asset_id: e for e in m.media}
    assert set(shipped) == {"clean", "voiceur"}  # Urdu audio only, in the Urdu package
    assert shipped["voiceur"].role == "explanation_audio" and shipped["voiceur"].alt_text == ""
    assert shipped["clean"].alt_text == "متن"
    assert m.excluded_media == 4
    totals = m.to_dict()["totals"]
    assert isinstance(totals, dict)
    assert totals["total_bytes"] == 1000 + 20 and totals["lite_bytes"] == 1010


def test_lessons_without_a_signed_lesson_package_or_in_another_package_are_left_out() -> None:
    source = FakeSource(
        [
            _published("L1"),
            _published("L-unpinned"),  # e.g. unpublished between the two reads
            _published("L-g5", grade="G5"),
            _published("L-en-only", locales=("en",)),
        ],
        {},
    )
    svc = _service(source, [_pin("L1"), _pin("L-g5"), _pin("L-en-only")])
    m = svc.manifest("pk-ncp", "G4", "math", "ur")
    assert m is not None and [e.lesson_id for e in m.lessons] == ["L1"]
    assert svc.manifest("pk-ncp", "G9", "math", "ur") is None
    index = svc.index()["packages"]
    assert isinstance(index, list)
    ids = {p["package_id"] for p in index}
    assert ids == {
        "cpkg/pk-ncp/G4/math/ur",
        "cpkg/pk-ncp/G4/math/en",
        "cpkg/pk-ncp/G5/math/ur",
        "cpkg/pk-ncp/G5/math/en",
    }


def test_release_advances_only_on_change_and_the_delta_is_correct() -> None:
    source = FakeSource([_published("L1", visual_refs=("d1",))], {"d1": _asset("d1")})
    pins = [_pin("L1")]
    svc = _service(source, pins)
    first = svc.manifest("pk-ncp", "G4", "math", "ur")
    again = svc.manifest("pk-ncp", "G4", "math", "ur", since=1)
    assert first is not None and again is not None
    assert first.release_no == again.release_no == 1
    assert again.delta is not None and again.delta.empty

    # A lesson is republished (new content hash), a second lesson appears, the diagram is flagged.
    pins[0] = _pin("L1", "d" * 64)
    pins.append(_pin("L2"))
    source.lessons.append(_published("L2"))
    source.assets["d1"] = _asset("d1", status="flagged")
    third = svc.manifest("pk-ncp", "G4", "math", "ur", since=1)
    assert third is not None and third.release_no == 2
    assert third.delta is not None
    assert third.delta.added == ("lesson:L2",)
    assert third.delta.changed == ("lesson:L1",)
    assert third.delta.removed == ("media:d1",)
    assert third.delta.bytes == 2000
    # Unknown / future releases get no delta: the device fetches whatever it is missing.
    unknown = svc.manifest("pk-ncp", "G4", "math", "ur", since=7)
    assert unknown is not None and unknown.delta is None


def test_signature_verifies_and_binds_package_release_and_hash() -> None:
    source = FakeSource([_published("L1")], {})
    svc = _service(source, [_pin("L1")])
    m = svc.manifest("pk-ncp", "G4", "math", "ur")
    assert m is not None
    signer = Ed25519PackageSigner(DEFAULT_OFFLINE_SIGNING_SEED, "dev-ed25519-1")
    pub = bytes.fromhex(signer.public_key_hex)
    sig = bytes.fromhex(m.signature)
    assert m.signing_key_id == "dev-ed25519-1"
    assert ed25519.verify(sig, signing_payload(m.package_id, m.version, m.content_hash), pub)
    for payload in (
        signing_payload(m.package_id, "2", m.content_hash),  # another release
        signing_payload(m.package_id, m.version, "0" * 64),  # other content
        signing_payload("cpkg/pk-ncp/G4/math/en", m.version, m.content_hash),  # other package
        signing_payload(f"pkg/{m.package_id[5:]}", m.version, m.content_hash),  # lesson namespace
    ):
        assert not ed25519.verify(sig, payload, pub)
    # The served document recomputes to the signed hash.
    body = m.to_dict()
    doc = {"package_id": body["package_id"], "lessons": body["lessons"], "media": body["media"]}
    assert document_hash(doc) == m.content_hash


def test_media_is_served_only_for_shipped_clean_assets() -> None:
    lesson = _published("L1", visual_refs=("clean", "flagged"))
    source = FakeSource(
        [lesson],
        {
            "clean": _asset("clean"),
            "flagged": _asset("flagged", status="flagged"),
            "x": _asset("x"),
        },
    )
    source.blobs["clean"] = b"<svg/>"
    svc = _service(source, [_pin("L1")])
    assert svc.media("clean") == ("image/svg+xml", b"<svg/>", "clean" * 8)
    assert svc.media("flagged") is None
    assert svc.media("x") is None  # registered and clean, but no published lesson uses it


# ---------------------------------------------------------------------- composed app (SQLite)


def _auth(role: str, sub: str = "pkg-stu") -> dict[str, str]:
    token = sign_hs256({"sub": sub, "role": role, "exp": int(time.time()) + 3600}, _SECRET)
    return {"Authorization": f"Bearer {token}"}


def _register(client: TestClient, data: bytes, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "kind": "diagram",
        "mime": "image/svg+xml",
        "content_base64": base64.b64encode(data).decode(),
        "origin": "authored",
        "license": "Taleem original",
        "alt_text": ALT,
    }
    body.update(over)
    r = client.post("/v1/studio/media", json=body, headers=_auth("subject_author", "author-1"))
    assert r.status_code == 201, r.text
    return dict(r.json())


def _studio(app: FastAPI, fn: Any) -> None:
    with cs_uow(app.state.studio_session_factory) as uow:
        svc = CurriculumStudioService(
            uow.lessons,
            uow.publish,
            clock=lambda: 1000.0,
            audio_assets=studio_audio_resolver(uow.audio_assets, production=False),
            visual_assets=studio_visual_resolver(uow.visual_assets, production=False),
        )
        fn(svc)
        uow.commit()


def _publish(app: FastAPI, lesson: Lesson) -> None:
    key = lesson.lesson_id
    _studio(app, lambda s: s.create(lesson))
    _studio(app, lambda s: s.submit(key, "subject_author"))
    for role in _REVIEW_ROLES:
        _studio(app, lambda s, role=role: s.review(key, ReviewAction.APPROVE, role))
    _studio(app, lambda s: s.publish(key, "curriculum_architect", "v1"))


@pytest.fixture
def world() -> dict[str, Any]:
    app = create_app(Settings(database_url=""))
    client = TestClient(app)
    diagram = _register(client, SVG)
    doomed = _register(client, SVG2)
    draft_only = _register(client, SVG_DRAFT)
    audio = _register(client, MP3, kind="audio", mime="audio/mpeg", alt_text={})

    lesson = build_fractions_lesson()
    alt = lesson.visual_concepts[0].alt_text
    lesson.visual_concepts = [
        MediaRef(media_id=diagram["id"], kind="diagram", alt_text=alt),
        MediaRef(media_id=doomed["storage_key"], kind="svg", alt_text=alt),
        lesson.visual_concepts[0],  # the synthetic fixture ref: never registered, never shipped
    ]
    lesson.student_explanation.audio_ref = {
        Locale.UR: audio["storage_key"],
        Locale.EN: "audio/en/fractions.mp3",  # fixture ref, unregistered
    }
    _publish(app, lesson)

    draft = build_fractions_lesson()
    draft.lesson_id = "L-math-g4-draft"
    draft.visual_concepts = [MediaRef(media_id=draft_only["id"], kind="diagram", alt_text=alt)]
    _studio(app, lambda s: s.create(draft))
    return {
        "app": app,
        "client": client,
        "diagram": diagram,
        "doomed": doomed,
        "draft_only": draft_only,
        "audio": audio,
    }


PATH = "/v1/offline/curriculum/PK-NCP/G4/math/ur"


def test_manifest_lists_published_lessons_and_clean_media_only(world: dict[str, Any]) -> None:
    client: TestClient = world["client"]
    h = _auth("student")
    r = client.get(PATH, headers=h)
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["package_id"] == "cpkg/PK-NCP/G4/math/ur" and m["release"] == 1
    assert [e["lesson_id"] for e in m["lessons"]] == [LESSON_KEY]  # the draft is not there
    lesson_pkg = client.get(f"/v1/offline/packages/{LESSON_KEY}", headers=h).json()["manifest"]
    assert m["lessons"][0]["content_hash"] == lesson_pkg["content_hash"]
    ids = {e["asset_id"] for e in m["media"]}
    assert ids == {world["diagram"]["id"], world["doomed"]["id"], world["audio"]["id"]}
    assert world["draft_only"]["id"] not in ids
    assert m["excluded_media"] == 1  # the fixture diagram ref
    by_id = {e["asset_id"]: e for e in m["media"]}
    assert by_id[world["diagram"]["id"]]["alt_text"] == ALT["ur"]
    assert by_id[world["audio"]["id"]]["sha256"] == world["audio"]["content_hash"]
    assert m["totals"]["audio_bytes"] == len(MP3)
    assert m["totals"]["lite_bytes"] == m["totals"]["total_bytes"] - len(MP3)
    # English package: no Urdu audio (its English audio ref is not a registered asset).
    en = client.get("/v1/offline/curriculum/PK-NCP/G4/math/en", headers=h).json()
    assert world["audio"]["id"] not in {e["asset_id"] for e in en["media"]}
    assert en["excluded_media"] == 2

    index = client.get("/v1/offline/curriculum", headers=h).json()["packages"]
    ur = next(p for p in index if p["package_id"] == m["package_id"])
    assert ur["release"] == 1 and ur["content_hash"] == m["content_hash"]
    assert ur["totals"]["lesson_count"] == 1


def test_signature_verifies_with_the_served_public_key(world: dict[str, Any]) -> None:
    client: TestClient = world["client"]
    h = _auth("student")
    m = client.get(PATH, headers=h).json()
    keys = client.get("/v1/offline/signing-keys", headers=h).json()["keys"]
    pub = next(k for k in keys if k["key_id"] == m["signing_key_id"])["public_key_hex"]
    payload = signing_payload(m["package_id"], m["version"], m["content_hash"])
    assert ed25519.verify(bytes.fromhex(m["signature"]), payload, bytes.fromhex(pub))
    doc = {"package_id": m["package_id"], "lessons": m["lessons"], "media": m["media"]}
    assert document_hash(doc) == m["content_hash"]


def test_a_diagram_flagged_after_publication_leaves_in_the_next_release(
    world: dict[str, Any],
) -> None:
    client: TestClient = world["client"]
    app: FastAPI = world["app"]
    h = _auth("student")
    first = client.get(PATH, headers=h).json()
    doomed = world["doomed"]["id"]
    assert client.get(f"/v1/offline/curriculum/media/{doomed}", headers=h).status_code == 200
    with app.state.studio_session_factory() as session:
        session.execute(
            update(MediaAssetRow).where(MediaAssetRow.id == doomed).values(scan_status="flagged")
        )
        session.commit()
    second = client.get(f"{PATH}?since={first['release']}", headers=h).json()
    assert second["release"] == first["release"] + 1
    assert second["content_hash"] != first["content_hash"]
    assert second["delta"] == {
        "since": 1,
        "added": [],
        "changed": [],
        "removed": [f"media:{doomed}"],
        "bytes": 0,
    }
    assert doomed not in {e["asset_id"] for e in second["media"]}
    assert client.get(f"/v1/offline/curriculum/media/{doomed}", headers=h).status_code == 404
    current = client.get(f"{PATH}?since={second['release']}", headers=h).json()
    assert current["release"] == second["release"] and current["delta"]["removed"] == []
    assert client.get(f"{PATH}?since=99", headers=h).json()["delta"] is None


def test_media_downloads_whole_and_in_chunks(world: dict[str, Any]) -> None:
    client: TestClient = world["client"]
    h = _auth("student")
    audio = world["audio"]
    url = f"/v1/offline/curriculum/media/{audio['id']}"
    whole = client.get(url, headers=h)
    assert whole.status_code == 200 and whole.content == MP3
    assert whole.headers["etag"] == f'"{audio["content_hash"]}"'
    assert whole.headers["content-type"].startswith("audio/mpeg")
    parts = [
        client.get(url, params={"offset": off, "length": 300}, headers=h)
        for off in range(0, len(MP3), 300)
    ]
    assert all(p.status_code == 206 for p in parts)
    assert b"".join(p.content for p in parts) == MP3
    ranged = client.get(url, headers={**h, "Range": "bytes=10-19"})
    assert ranged.status_code == 206 and ranged.content == MP3[10:20]
    assert ranged.headers["content-range"] == f"bytes 10-19/{len(MP3)}"
    assert client.get(url, params={"offset": len(MP3)}, headers=h).status_code == 416
    assert client.get(url, headers={**h, "Range": "bytes=0-1,4-5"}).status_code == 416
    # Clean, registered, but only a draft uses it: not served to learners.
    draft_url = f"/v1/offline/curriculum/media/{world['draft_only']['id']}"
    assert client.get(draft_url, headers=h).status_code == 404
    assert client.get("/v1/offline/curriculum/media/nope", headers=h).status_code == 404


def test_access_rules(world: dict[str, Any]) -> None:
    client: TestClient = world["client"]
    assert client.get(PATH).status_code == 401
    assert client.get("/v1/offline/curriculum").status_code == 401
    assert client.get(PATH, headers=_auth("guardian", "g-1")).status_code == 403
    assert client.get(PATH, headers=_auth("mentor", "m-1")).status_code == 200
    h = _auth("student")
    assert client.get("/v1/offline/curriculum/PK-NCP/G9/math/ur", headers=h).status_code == 404
    assert client.get("/v1/offline/curriculum/PK-NCP/G4/math/UR", headers=h).status_code == 404


def test_lesson_media_lists_what_the_package_ships_for_that_lesson_only() -> None:
    l1 = _published("L1", visual_refs=("d1", "flagged"), audio_refs={"ur": "v-ur", "en": "v-en"})
    l2 = _published("L2", visual_refs=("d2",))
    source = FakeSource(
        [l1, l2],
        {
            "d1": _asset("d1"),
            "d2": _asset("d2"),
            "flagged": _asset("flagged", status="flagged"),
            "v-ur": _asset("vur", kind="audio"),
            "v-en": _asset("ven", kind="audio"),
        },
    )
    svc = _service(source, [_pin("L1"), {**_pin("L2"), "objective_code": "OBJ-2"}])
    ur = svc.lesson_media(lesson_id="L1", locale="ur")
    assert ur is not None and ur["lesson_id"] == "L1" and ur["locale"] == "ur"
    media = ur["media"]
    assert isinstance(media, list)
    assert {m["asset_id"] for m in media} == {"d1", "vur"}  # no flagged, no English audio
    package = svc.manifest("pk-ncp", "G4", "math", "ur")
    assert package is not None
    shipped = {e.asset_id: e.hashed() for e in package.media}
    assert all(shipped[m["asset_id"]] == m for m in media)  # the very entries the package lists
    by_objective = svc.lesson_media(objective_code="OBJ-2", locale="fr")
    assert by_objective is not None and by_objective["lesson_id"] == "L2"
    assert by_objective["locale"] == "ur"  # unknown locale: the lesson's first one
    other = by_objective["media"]
    assert isinstance(other, list) and [m["asset_id"] for m in other] == ["d2"]
    assert svc.lesson_media(lesson_id="nope") is None
    assert svc.lesson_media() is None


def test_lesson_media_route(world: dict[str, Any]) -> None:
    client: TestClient = world["client"]
    h = _auth("student")
    url = "/v1/offline/curriculum/lesson-media"
    r = client.get(url, params={"lesson_id": LESSON_KEY, "locale": "ur"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    package = client.get(PATH, headers=h).json()
    assert body["lesson_id"] == LESSON_KEY
    assert sorted(body["media"], key=lambda m: m["asset_id"]) == sorted(
        package["media"], key=lambda m: m["asset_id"]
    )
    assert client.get(url, headers=h).status_code == 422
    assert client.get(url, params={"lesson_id": "nope"}, headers=h).status_code == 404
    draft = client.get(url, params={"lesson_id": "L-math-g4-draft"}, headers=h)
    assert draft.status_code == 404  # a draft never ships
    assert client.get(url, params={"lesson_id": LESSON_KEY}).status_code == 401
    guardian = _auth("guardian", "g-1")
    assert client.get(url, params={"lesson_id": LESSON_KEY}, headers=guardian).status_code == 403
