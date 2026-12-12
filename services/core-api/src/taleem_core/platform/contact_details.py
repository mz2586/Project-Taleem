"""Remove contact details a child types into free text, before the text is stored.

A child has no phone number, email or address anywhere in Taleem by design. Free-text answers
(homework, open activities) are the one place a child could still type one, for example by signing
a note or describing where they live. This module finds the three kinds a stranger could use to
reach a child and replaces each with a fixed placeholder:

* ``phone``: a Pakistani mobile or landline number, an international number, or any run of ten or
  more digits written with only spaces, dashes or dots between them.
* ``email``: an email address.
* ``address``: a house, flat, plot, street or lane *number* (``House 12``, ``گلی نمبر ۵``).

It is deliberately narrow so that ordinary answers survive. Numbers written with thousands
separators (``1,000,000``), numbers of up to nine digits (Grade 4 place value), times and money
amounts are never touched. Eastern Arabic and Urdu digits count as digits.

Pure and deterministic: no I/O, no logging of the text. Callers record only the *kinds* removed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

PLACEHOLDER = "[…]"

# Urdu (Extended Arabic-Indic) and Arabic-Indic digits, normalised to ASCII for matching only.
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

_D = r"[0-9۰-۹٠-٩]"
_SEP = r"[ \t.\-]"

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# International (+92 300 1234567, 0092-...), or a digit run of 10+ digits with only space, dash or
# dot separators (03001234567, 0300-1234567, 042 3576 1234). Commas are not separators, so
# 1,234,567,890 stays an ordinary number (a comma followed by a space still ends a phone number).
_PHONE = re.compile(
    rf"(?<![0-9۰-۹٠-٩])(?<![0-9۰-۹٠-٩],)(?:(?:\+|00){_D}{{1,3}}{_SEP}?)?(?:{_D}{_SEP}?){{9,}}{_D}"
    rf"(?![0-9۰-۹٠-٩])(?!,[0-9۰-۹٠-٩])"
)

_ADDRESS = re.compile(
    rf"\b(?:house|home|flat|apartment|plot|street|st\.?|lane|gali|block|sector)"
    rf"\s*(?:no\.?|number|#)?\s*{_D}+(?:{_SEP}?[A-Za-z0-9/\-])*"
    rf"|(?:مکان|گھر|فلیٹ|پلاٹ|گلی|سٹریٹ|بلاک|سیکٹر)\s*(?:نمبر|نمبرز|#)\s*{_D}+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Redaction:
    """The text to store and the kinds removed (sorted, de-duplicated). Never the removed text."""

    text: str
    removed: tuple[str, ...]

    @property
    def changed(self) -> bool:
        return bool(self.removed)


def _is_phone(candidate: str) -> bool:
    digits = re.sub(r"\D", "", candidate.translate(_DIGITS))
    return 10 <= len(digits) <= 15


def remove_contact_details(text: str) -> Redaction:
    """Replace each phone number, email address and house/street number with ``PLACEHOLDER``."""
    removed: set[str] = set()

    def sub(kind: str) -> Callable[[re.Match[str]], str]:
        def repl(match: re.Match[str]) -> str:
            if kind == "phone" and not _is_phone(match.group(0)):
                return match.group(0)
            removed.add(kind)
            return PLACEHOLDER

        return repl

    out = _EMAIL.sub(sub("email"), text)
    out = _PHONE.sub(sub("phone"), out)
    out = _ADDRESS.sub(sub("address"), out)
    return Redaction(text=out, removed=tuple(sorted(removed)))
