"""Lesson media: registration rules, a deterministic safety scan, and visual resolution.

A lesson's diagrams (``visual_concepts``) and recorded audio are separate, reviewed assets. Until
now the media registry (``media_asset``) existed but nothing could register an asset, and a
diagram ref was never checked against it. This module is the pure half of that workflow:

* ``check_upload`` — what may be registered: an allow-listed kind and MIME type, a size cap, an
  origin and licence the provenance rule accepts (original, CC0 or licensed: never a scan of a
  textbook), and **alt text** for every visual asset in each locale the caller requires.
* ``scan`` — a deterministic content check run before an asset can ever be served to a child.
  Raster images and audio must start with the magic bytes of their declared type. SVG must be plain
  vector markup: no script, no event handlers, no ``foreignObject``, no external or ``javascript:``
  references, no embedded HTML/iframes, no DTD/entities (billion-laughs). Anything else is
  ``flagged`` and never resolves.
* ``storage_key`` — content-addressed (``media/<kind>/<sha256>.<ext>``), so the same bytes are one
  asset however often they are uploaded.
* ``VisualAssetResolver`` — the accessibility gate's port for diagram refs, mirroring the audio
  resolver: production resolves only registered, ``clean`` visual assets; the synthetic dev/test
  fixture refs resolve outside production only.

Pure stdlib; no I/O.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol

VISUAL_KINDS: frozenset[str] = frozenset({"svg", "diagram", "image"})
AUDIO_KINDS: frozenset[str] = frozenset({"audio"})
KINDS: frozenset[str] = VISUAL_KINDS | AUDIO_KINDS

# MIME type -> file extension. Kept short on purpose: formats a low-end Android browser renders and
# plays natively, and that the scan below can check.
MIME_EXT: Mapping[str, str] = {
    "image/svg+xml": "svg",
    "image/png": "png",
    "image/webp": "webp",
    "image/jpeg": "jpg",
    "audio/mpeg": "mp3",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
}
_KIND_MIMES: Mapping[str, frozenset[str]] = {
    "svg": frozenset({"image/svg+xml"}),
    "diagram": frozenset({"image/svg+xml", "image/png", "image/webp"}),
    "image": frozenset({"image/png", "image/webp", "image/jpeg"}),
    "audio": frozenset({"audio/mpeg", "audio/ogg", "audio/mp4"}),
}
# Size caps keep a lesson downloadable on 3G and inside the offline package budget.
MAX_BYTES: Mapping[str, int] = {
    "svg": 300_000,
    "diagram": 600_000,
    "image": 600_000,
    "audio": 5_000_000,
}
ORIGINS: frozenset[str] = frozenset({"authored", "cc0", "licensed"})

# Synthetic fixture visual refs — dev/test only, never registered in production (as for audio).
SYNTHETIC_FIXTURE_VISUALS: frozenset[str] = frozenset({"m1", "m-fraction-circle"})


class MediaRejectedError(ValueError):
    """The upload breaks a registration rule. ``field`` names the input at fault."""

    def __init__(self, message: str, field: str) -> None:
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class ScanResult:
    status: str  # "clean" | "flagged"
    reasons: tuple[str, ...] = ()

    @property
    def clean(self) -> bool:
        return self.status == "clean"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def storage_key(kind: str, mime: str, data: bytes) -> str:
    return f"media/{kind}/{content_hash(data)}.{MIME_EXT[mime]}"


def check_upload(
    *,
    kind: str,
    mime: str,
    data: bytes,
    origin: str,
    license: str,
    alt_text: Mapping[str, str],
    required_alt_locales: Iterable[str],
) -> None:
    """Raise ``MediaRejectedError`` unless the upload may be registered (it is then scanned)."""
    if kind not in KINDS:
        raise MediaRejectedError(f"kind must be one of {sorted(KINDS)}", "kind")
    if mime not in _KIND_MIMES[kind]:
        raise MediaRejectedError(f"{kind} must be one of {sorted(_KIND_MIMES[kind])}", "mime")
    if not data:
        raise MediaRejectedError("the file is empty", "content")
    if len(data) > MAX_BYTES[kind]:
        raise MediaRejectedError(f"{kind} files are capped at {MAX_BYTES[kind]} bytes", "content")
    if origin not in ORIGINS:
        raise MediaRejectedError(f"origin must be one of {sorted(ORIGINS)}", "origin")
    if not license.strip():
        raise MediaRejectedError(
            "a licence is required (e.g. 'Taleem original', 'CC0-1.0')", "license"
        )
    if "all rights reserved" in license.lower():
        raise MediaRejectedError(
            "an all-rights-reserved asset cannot be used (provenance rule)", "license"
        )
    if origin == "cc0" and "cc0" not in license.lower():
        raise MediaRejectedError("a CC0 asset must say CC0 in its licence", "license")
    if kind in VISUAL_KINDS:
        missing = [loc for loc in required_alt_locales if not (alt_text.get(loc) or "").strip()]
        if missing or not any(v.strip() for v in alt_text.values()):
            raise MediaRejectedError(
                f"alt text is required for every diagram, in: {', '.join(missing) or 'any locale'}",
                "alt_text",
            )


_MAGIC: Mapping[str, tuple[bytes, ...]] = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "audio/mpeg": (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"),
    "audio/ogg": (b"OggS",),
}

_SVG_FORBIDDEN: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("script element", re.compile(r"<\s*script\b", re.I)),
    ("event handler attribute", re.compile(r"\son[a-z]+\s*=", re.I)),
    ("foreignObject element", re.compile(r"<\s*foreignObject\b", re.I)),
    ("javascript: URL", re.compile(r"javascript\s*:", re.I)),
    ("data: URL other than an image", re.compile(r"data\s*:\s*(?!image/(?:png|jpeg|webp))", re.I)),
    (
        "external reference",
        re.compile(r"(?:xlink:)?href\s*=\s*[\"']\s*(?:https?:|//|file:)", re.I),
    ),
    ("embedded HTML", re.compile(r"<\s*(?:iframe|embed|object|html|body|link|meta)\b", re.I)),
    ("DTD or entity", re.compile(r"<!\s*(?:DOCTYPE|ENTITY)", re.I)),
    ("CSS import or url()", re.compile(r"@import|url\s*\(\s*[\"']?\s*(?:https?:|//)", re.I)),
)


def scan(kind: str, mime: str, data: bytes) -> ScanResult:
    """Deterministic pre-serve check. ``flagged`` assets never resolve for a lesson."""
    reasons: list[str] = []
    if mime == "image/svg+xml":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return ScanResult("flagged", ("SVG is not UTF-8 text",))
        if not re.search(r"<\s*svg\b", text, re.I):
            reasons.append("no <svg> root element")
        reasons.extend(name for name, pattern in _SVG_FORBIDDEN if pattern.search(text))
    elif mime == "image/webp":
        if not (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
            reasons.append("not a WebP file")
    elif mime == "audio/mp4":
        if data[4:8] != b"ftyp":
            reasons.append("not an MP4/M4A audio file")
    else:
        if not any(data.startswith(m) for m in _MAGIC.get(mime, ())):
            reasons.append(f"content does not match {mime}")
    return ScanResult("flagged" if reasons else "clean", tuple(reasons))


class VisualAssetResolver(Protocol):
    def exists(self, ref: str) -> bool:
        """True iff ``ref`` names a registered, clean visual asset (svg, diagram or image)."""
        ...


@dataclass(frozen=True)
class KnownVisualAssets:
    refs: frozenset[str]

    def exists(self, ref: str) -> bool:
        return ref.strip() in self.refs


@dataclass(frozen=True)
class AnyVisualResolver:
    resolvers: tuple[VisualAssetResolver, ...]

    def exists(self, ref: str) -> bool:
        return any(r.exists(ref) for r in self.resolvers)


FIXTURE_VISUALS = KnownVisualAssets(SYNTHETIC_FIXTURE_VISUALS)
