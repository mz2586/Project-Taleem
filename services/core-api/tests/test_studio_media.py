"""Lesson media registration (diagrams, recorded audio) and diagram-ref resolution.

Upload rules (kind and MIME allow-list, size caps, provenance licence, alt text in the pack's
language of instruction), the deterministic scan (SVG script, handlers, external refs, DTD; magic
bytes), content addressing and de-duplication, the Studio API and its permissions, and the
accessibility gate refusing a diagram ref that is not a registered, clean asset.
"""

from __future__ import annotations

import base64
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from taleem_core.auth.jwt_verifier import sign_hs256
from taleem_core.contexts.curriculum_studio.adapters.persistence import (
    SqlMediaVisualResolver,
    studio_visual_resolver,
    unit_of_work,
)
from taleem_core.contexts.curriculum_studio.domain import media
from taleem_core.contexts.curriculum_studio.domain.content import MediaRef
from taleem_core.contexts.curriculum_studio.domain.quality import Gate
from taleem_core.contexts.curriculum_studio.domain.validation import validate
from taleem_core.main import create_app
from taleem_core.platform.config import Settings
from tests.studio_helpers import loc, make_valid_lesson

_SECRET = "dev-only-not-secret"  # noqa: S105 (local-env dev secret)

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle r="4"/></svg>'
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
MP3 = b"ID3" + b"\x00" * 64
ALT = {"ur": "ایک دائرہ", "en": "A circle"}


def _upload(**over: Any) -> dict[str, Any]:
    args: dict[str, Any] = {
        "kind": "diagram",
        "mime": "image/svg+xml",
        "data": SVG,
        "origin": "authored",
        "license": "Taleem original",
        "alt_text": ALT,
        "required_alt_locales": ["ur"],
    }
    args.update(over)
    return args


# ------------------------------------------------------------------------------- upload rules


def test_a_valid_diagram_passes() -> None:
    media.check_upload(**_upload())


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"kind": "video"}, "kind"),
        ({"mime": "application/pdf"}, "mime"),
        ({"kind": "audio", "mime": "image/svg+xml"}, "mime"),
        ({"data": b""}, "content"),
        ({"kind": "svg", "data": b"<svg>" + b" " * 300_001}, "content"),
        ({"origin": "scanned"}, "origin"),
        ({"license": "  "}, "license"),
        ({"license": "© Publisher. All rights reserved."}, "license"),
        ({"origin": "cc0", "license": "free to use"}, "license"),
        ({"alt_text": {}}, "alt_text"),
        ({"alt_text": {"en": "A circle"}}, "alt_text"),  # Urdu (language of instruction) missing
        ({"alt_text": {"ur": "  "}, "required_alt_locales": []}, "alt_text"),
    ],
)
def test_upload_rules(over: dict[str, Any], field: str) -> None:
    with pytest.raises(media.MediaRejectedError) as exc:
        media.check_upload(**_upload(**over))
    assert exc.value.field == field


def test_audio_needs_no_alt_text() -> None:
    media.check_upload(**_upload(kind="audio", mime="audio/mpeg", data=MP3, alt_text={}))


def test_storage_key_is_content_addressed() -> None:
    key = media.storage_key("diagram", "image/svg+xml", SVG)
    assert key == f"media/diagram/{media.content_hash(SVG)}.svg"


# ------------------------------------------------------------------------------------- scan


@pytest.mark.parametrize(
    ("mime", "data"),
    [
        ("image/svg+xml", SVG),
        ("image/png", PNG),
        ("image/jpeg", b"\xff\xd8\xff\xe0" + b"\x00" * 8),
        ("image/webp", b"RIFF\x00\x00\x00\x00WEBPVP8 "),
        ("audio/mpeg", MP3),
        ("audio/ogg", b"OggS" + b"\x00" * 8),
        ("audio/mp4", b"\x00\x00\x00\x18ftypM4A "),
    ],
)
def test_genuine_files_scan_clean(mime: str, data: bytes) -> None:
    assert media.scan("diagram", mime, data).clean


@pytest.mark.parametrize(
    "svg",
    [
        "<svg><script>alert(1)</script></svg>",
        '<svg onload="alert(1)"></svg>',
        "<svg><foreignObject><div/></foreignObject></svg>",
        '<svg><a href="javascript:alert(1)">x</a></svg>',
        '<svg><image href="https://tracker.example/p.png"/></svg>',
        '<svg><use xlink:href="//evil.example/x.svg#a"/></svg>',
        '<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg>&a;</svg>',
        "<svg><iframe src=x></iframe></svg>",
        '<svg><style>@import "https://x.example/a.css";</style></svg>',
        '<svg><image href="data:text/html;base64,PHNjcmlwdD4="/></svg>',
        "<div>not an svg</div>",
    ],
)
def test_unsafe_svg_is_flagged(svg: str) -> None:
    result = media.scan("diagram", "image/svg+xml", svg.encode())
    assert result.status == "flagged" and result.reasons


@pytest.mark.parametrize(
    ("mime", "data"),
    [
        ("image/png", b"GIF89a"),
        ("audio/mpeg", b"<html>"),
        ("image/webp", b"RIFF0000WAVE"),
        ("audio/mp4", b"\x00\x00\x00\x18moov"),
        ("image/svg+xml", b"\xff\xfe<svg/>"),
    ],
)
def test_mismatched_content_is_flagged(mime: str, data: bytes) -> None:
    assert not media.scan("diagram", mime, data).clean


# --------------------------------------------------------------------- accessibility gate


def _visual_findings(lesson: Any, resolver: media.VisualAssetResolver | None) -> list[str]:
    result = validate(lesson, visual_assets=resolver)
    (gate,) = [g for g in result.gate_results if g.gate is Gate.ACCESSIBILITY]
    return [f.message for f in gate.findings if "visual concept" in f.message]


def test_an_unregistered_diagram_ref_blocks_the_gate() -> None:
    lesson = make_valid_lesson()
    lesson.visual_concepts = [MediaRef(media_id="made-up", kind="svg", alt_text=loc("x", "x"))]
    assert any("not a registered, clean asset" in m for m in _visual_findings(lesson, None))


def test_fixture_refs_pass_outside_production_only() -> None:
    lesson = make_valid_lesson()  # visual ref "m1" is a synthetic fixture
    nothing = media.KnownVisualAssets(frozenset())
    assert _visual_findings(lesson, None) == []
    assert _visual_findings(lesson, studio_visual_resolver(nothing, production=False)) == []
    blocked = _visual_findings(lesson, studio_visual_resolver(nothing, production=True))
    assert any("not a registered, clean asset" in m for m in blocked)


def test_demo_placeholders_still_pass_only_on_demo_lessons() -> None:
    lesson = make_valid_lesson()
    lesson.visual_concepts = [
        MediaRef(media_id="demo-placeholder/v1", kind="svg", alt_text=loc("x", "x"))
    ]
    assert any("demo placeholder" in m for m in _visual_findings(lesson, None))
    lesson.metadata.audience = "demo"
    assert _visual_findings(lesson, None) == []


# ------------------------------------------------------------------------------------- API


def _auth(role: str = "subject_author") -> dict[str, str]:
    token = sign_hs256({"sub": "u1", "role": role, "exp": int(time.time()) + 3600}, _SECRET)
    return {"Authorization": f"Bearer {token}"}


def _body(data: bytes = SVG, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "kind": "diagram",
        "mime": "image/svg+xml",
        "content_base64": base64.b64encode(data).decode(),
        "origin": "authored",
        "license": "Taleem original",
        "alt_text": ALT,
    }
    body.update(over)
    return body


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings(database_url="")))


def test_register_read_and_deduplicate(client: TestClient) -> None:
    r = client.post("/v1/studio/media", json=_body(), headers=_auth())
    assert r.status_code == 201, r.text
    asset = r.json()
    assert asset["scan_status"] == "clean" and asset["scan_reasons"] == []
    assert asset["storage_key"] == media.storage_key("diagram", "image/svg+xml", SVG)
    assert asset["alt_text"] == ALT and asset["byte_size"] == len(SVG)
    again = client.post("/v1/studio/media", json=_body(), headers=_auth("a11y_specialist"))
    assert again.status_code == 200 and again.json()["id"] == asset["id"]
    info = client.get(f"/v1/studio/media/{asset['id']}", headers=_auth("subject_expert"))
    assert info.status_code == 200 and info.json()["kind"] == "diagram"
    content = client.get(f"/v1/studio/media/{asset['id']}/content", headers=_auth())
    assert content.status_code == 200 and content.content == SVG
    assert content.headers["content-type"].startswith("image/svg+xml")
    assert "default-src 'none'" in content.headers["content-security-policy"]


def test_a_flagged_asset_is_registered_but_never_served(client: TestClient) -> None:
    evil = b'<svg onload="alert(1)"><circle r="1"/></svg>'
    r = client.post("/v1/studio/media", json=_body(evil), headers=_auth())
    assert r.status_code == 201 and r.json()["scan_status"] == "flagged"
    assert any("event handler" in x for x in r.json()["scan_reasons"])
    assert (
        client.get(f"/v1/studio/media/{r.json()['id']}/content", headers=_auth()).status_code == 404
    )


@pytest.mark.parametrize(
    ("role", "status"),
    [("student", 403), ("guardian", 403), ("subject_expert", 403), ("curriculum_architect", 201)],
)
def test_who_may_register(client: TestClient, role: str, status: int) -> None:
    assert client.post("/v1/studio/media", json=_body(), headers=_auth(role)).status_code == status


def test_rule_violations_are_422(client: TestClient) -> None:
    for body in (
        _body(alt_text={"en": "A circle"}),
        _body(license="All rights reserved"),
        _body(content_base64="not base64!!"),
        _body(pack="NO-SUCH-PACK"),
        _body(alt_text={"ur": "x" * 601}),
    ):
        r = client.post("/v1/studio/media", json=body, headers=_auth())
        assert r.status_code == 422, (body, r.text)


def test_unknown_asset_is_404(client: TestClient) -> None:
    for path in ("/v1/studio/media/nope", "/v1/studio/media/00000000-0000-0000-0000-000000000000"):
        assert client.get(path, headers=_auth()).status_code == 404
        assert client.get(f"{path}/content", headers=_auth()).status_code == 404


def test_a_registered_clean_diagram_resolves_by_id_and_key(client: TestClient) -> None:
    asset = client.post("/v1/studio/media", json=_body(), headers=_auth()).json()
    evil = client.post(
        "/v1/studio/media", json=_body(b"<svg><script/></svg>"), headers=_auth()
    ).json()
    audio = client.post(
        "/v1/studio/media",
        json=_body(MP3, kind="audio", mime="audio/mpeg", alt_text={}),
        headers=_auth(),
    ).json()
    with unit_of_work(client.app.state.studio_session_factory) as uow:  # type: ignore[attr-defined]
        resolver = SqlMediaVisualResolver(uow.session)
        assert resolver.exists(asset["id"]) and resolver.exists(asset["storage_key"])
        assert not resolver.exists(evil["id"])  # flagged
        assert not resolver.exists(audio["id"])  # not a visual kind
        assert not resolver.exists("") and not resolver.exists("m1")
        lesson = make_valid_lesson()
        lesson.visual_concepts = [
            MediaRef(media_id=asset["id"], kind="diagram", alt_text=loc("دائرہ", "circle"))
        ]
        assert _visual_findings(lesson, studio_visual_resolver(resolver, production=True)) == []
