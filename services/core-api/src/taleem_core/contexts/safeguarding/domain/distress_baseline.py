"""The baseline in-house distress classifier: deterministic, explainable, offline (pure stdlib).

It implements the ``DistressClassifier`` port (``application/ports.py``) with a weighted lexicon
and co-occurrence rules kept as **configuration** (``distress_lexicon.json`` next to this context),
so a safeguarding reviewer can read every rule and an engineer can change one without code. No
model, no network, no download: the same text always gives the same result, in-process.

It is a **recall-first** screen that improves on the exact phrase list (``disclosure.py``), which
still runs beside it (the service takes the union of the two). It is NOT clinically validated: the
lexicon and its evaluation set are engineering-authored and await M-Safe review.

Pipeline for one text:

0. **Readings.** The text is read as written and, where it differs, de-obfuscated: invisible
   characters (zero-width space / joiner / non-joiner, soft hyphen) removed instead of splitting
   the word, leetspeak inside a Latin word mapped back (``k1ll``, ``d13``, ``my$elf``),
   spelled-out letters joined (``d i e``, ``d.a.r``), and long run-together Latin words split into
   known words (``pleasedonttellanyone``). Every reading runs steps 1-6; the strongest result
   wins, so an extra reading can only add a signal, never remove one.
1. **Normalise** with the phrase screen's own ``normalise`` (NFKC, case fold, Arabic-keyboard
   letters folded to Urdu, diacritics and tatweel removed, punctuation to spaces), after mapping
   Arabic-Indic and Urdu digits to ASCII.
2. **Tokens and skeletons.** Each Latin-script token becomes its *skeleton*: every run of a
   repeated letter collapses to one (``hiiits`` → ``hits``, ``maarta`` → ``marta``, ``hoon`` →
   ``hon``), which absorbs elongation and most Roman-Urdu vowel doubling. In Urdu script only
   runs of three or more collapse (elongation), since doubled letters are real spelling there,
   and variant letters fold (bari-ye onto choti-ye, noon-ghunna onto noon, hamza forms onto the
   base letter) on both the text and the lexicon.
3. **Substitutions and joins.** Chat spellings are mapped (``2`` → ``to``, ``u`` → ``you``) and
   split compounds are joined (``my self`` → ``myself``, ``khud kushi`` → ``khudkushi``,
   ``خود کشی`` → ``خودکشی``), both from the lexicon file.
4. **Rules.** Each rule is a token pattern (word, ``stem*`` prefix, ``=word`` exact-only,
   ``(a|b)`` alternatives, ``@CLASS`` word classes, ``~N`` up to N skipped tokens) or a set of
   patterns that must co-occur within a window. Latin words of six or more letters also match one
   edit away (insert, delete, substitute or swap), for child spellings (``sucide``, ``tuches``).
5. **Modifiers** lower a rule's weight, never raise it: negation before or inside the match
   (``nobody hits me``; cancelled by ``stop``), a story or lesson frame anywhere in the text (much
   less when a first-person cue sits near the match), a hypothetical (``if someone ...``), no
   first-person cue near a rule that needs one, and category-specific dampeners (an accident, a
   game, a surprise party, "sometimes ... but then I feel better"). An idiom (``dying to play``,
   ``beat me at ludo``) overlapping a match removes it.
6. **Scores.** Per category, the rules that fired combine as a noisy-OR:
   ``1 - prod(1 - weight)``. ``escalate`` at or above the escalate threshold in any category,
   ``review`` at or above the review threshold, else ``none``.

Evidence is the rule id and token span only (see ``distress.Evidence``); nothing here logs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from .disclosure import normalise
from .distress import (
    CONCERN_CATEGORY,
    DECISION_ORDER,
    Decision,
    DistressCategory,
    DistressResult,
    Evidence,
)
from .model import CATEGORY_PRIORITY, PRIORITY_ORDER

LEXICON_PATH = Path(__file__).resolve().parents[1] / "distress_lexicon.json"
MAX_TOKENS = 4000  # a homework answer is far shorter; beyond this the tail is not read (flagged)
FUZZY_MIN_LEN = 6

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LATIN = re.compile(r"[a-z]")
_RUN = re.compile(r"(.)\1+")
_LONG_RUN = re.compile(r"(.)\1{2,}")
_GAP = re.compile(r"^~(\d+)$")

# Urdu-script letters a child's keyboard produces in more than one form, folded onto one form
# for MATCHING only (the lexicon is folded the same way, so a rule written either way still
# matches): hamza-carrying and Arabic variants onto the base letter, bari-ye onto choti-ye and
# noon-ghunna onto noon (children type ``ہون`` for ``ہوں``, ``مجھی`` for ``مجھے``).
_URDU_SKELETON = str.maketrans(
    {
        "ۂ": "ہ",
        "ۀ": "ہ",
        "ۃ": "ہ",
        "ة": "ہ",
        "ۓ": "ی",
        "ے": "ی",
        "ں": "ن",
        "أ": "ا",
        "إ": "ا",
        "ٱ": "ا",
    }
)
# Invisible format characters (zero-width space / non-joiner / joiner, word joiner, BOM, soft
# hyphen, direction marks). ``normalise`` turns them into spaces, which splits a word they sit
# inside; the de-obfuscated reading (step 0) removes them instead.
_INVISIBLE = "​‌‍⁠﻿­‎‏؜᠎"
_DROP_INVISIBLE = str.maketrans(dict.fromkeys(_INVISIBLE, ""))
# Leetspeak inside a Latin word (``k1ll``, ``d13``, ``h@te``, ``$ad``). Only a run with at least
# two letters is read this way, never a number, an ordinal (``3rd``) or ``q3``.
_LEET = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "8": "ate"}
_LEET |= {"@": "a", "$": "s", "!": "i", "|": "i"}
_LEET_CHUNK = re.compile(r"[A-Za-z0-9@$!|]+")
_ORDINAL = re.compile(r"^\d+(st|nd|rd|th)$", re.IGNORECASE)


def skeleton(token: str) -> str:
    """The matching form of one normalised token (see step 2 of the module docstring)."""
    if _LATIN.search(token):
        return _RUN.sub(r"\1", token)
    return _LONG_RUN.sub(r"\1", token.translate(_URDU_SKELETON))


def _deleet_chunk(match: re.Match[str]) -> str:
    chunk = match.group(0)
    lead = len(chunk) - len(chunk.lstrip("@!|$"))
    body = chunk[lead:].rstrip("!|")
    tail = chunk[lead + len(body) :]
    letters = sum(ch.isalpha() for ch in body)
    if letters < 2 or body.isalpha() or _ORDINAL.match(body):
        return chunk
    return chunk[:lead] + "".join(_LEET.get(ch, ch) for ch in body) + tail


def deobfuscate(text: str) -> str:
    """The de-obfuscated reading of ``text`` (step 0): invisible characters removed and
    leetspeak inside Latin words mapped to letters. Spaced-out letters are joined later, on
    tokens (``tokenize(..., deobfuscated=True)``)."""
    return _LEET_CHUNK.sub(_deleet_chunk, text.translate(_DROP_INVISIBLE))


_ONE_LETTER_WORDS = frozenset("iau")


def _join_spelled_out(tokens: list[str], *, keep_word_before: bool = False) -> list[str]:
    """Join a run of three or more single Latin letters into one word (``d i e``, ``k.i.l.l``).
    With ``keep_word_before``, a leading ``i``/``a``/``u`` stays a word of its own when the rest
    is still three letters or more (``I w a n t`` = ``i want``, not ``iwant``)."""
    out: list[str] = []
    run: list[str] = []
    for tok in [*tokens, ""]:
        if len(tok) == 1 and _LATIN.match(tok):
            run.append(tok)
            continue
        if keep_word_before and len(run) >= 4 and run[0] in _ONE_LETTER_WORDS:
            out.append(run.pop(0))
        out.extend(["".join(run)] if len(run) >= 3 else run)
        run = []
        if tok:
            out.append(tok)
    return out


def _within_one_edit(a: str, b: str) -> bool:
    """Damerau-Levenshtein distance <= 1 (one insert, delete, substitute or adjacent swap)."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]]
            and a[diff[1]] == b[diff[0]]
        )
    short, long_ = (a, b) if la < lb else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1 :]


# ------------------------------------------------------------------------------------ lexicon


@dataclass(frozen=True)
class Slot:
    """One token position of a pattern: any of these words, stems or fuzzy words."""

    exact: frozenset[str]
    prefixes: tuple[str, ...]
    fuzzy: tuple[str, ...]

    def matches(self, token: str) -> bool:
        if token in self.exact:
            return True
        if any(token.startswith(p) for p in self.prefixes):
            return True
        if len(token) >= FUZZY_MIN_LEN - 1 and _LATIN.search(token):
            return any(_within_one_edit(token, f) for f in self.fuzzy)
        return False


@dataclass(frozen=True)
class Pattern:
    slots: tuple[Slot, ...]
    gaps: tuple[int, ...]  # gaps[i]: tokens that may be skipped before slots[i] (gaps[0] == 0)

    def find(self, toks: Sequence[str]) -> list[tuple[int, int, frozenset[int]]]:
        """Every match as ``(start, end, matched token indices)``, the shortest per start."""
        found: list[tuple[int, int, frozenset[int]]] = []
        first = self.slots[0]
        for start, tok in enumerate(toks):
            if not first.matches(tok):
                continue
            hit = self._extend(toks, 1, start + 1, (start,))
            if hit is not None:
                found.append((start, hit[-1] + 1, frozenset(hit)))
        return found

    def _extend(
        self, toks: Sequence[str], k: int, pos: int, got: tuple[int, ...]
    ) -> tuple[int, ...] | None:
        if k == len(self.slots):
            return got
        slot, gap = self.slots[k], self.gaps[k]
        for j in range(pos, min(len(toks), pos + gap + 1)):
            if slot.matches(toks[j]):
                hit = self._extend(toks, k + 1, j + 1, (*got, j))
                if hit is not None:
                    return hit
        return None


@dataclass(frozen=True)
class Rule:
    rule_id: str
    category: DistressCategory
    weight: float
    patterns: tuple[Pattern, ...]  # one pattern, or several that must co-occur
    within: int  # co-occurrence window (tokens) when there are several patterns
    negatable: bool  # False when the negation is part of the meaning ("dont want to live")
    needs_first_person: bool
    skip: frozenset[str] = frozenset()  # modifiers that do not apply (e.g. "hypothetical")


@dataclass(frozen=True)
class Frame:
    frame_id: str
    patterns: tuple[Pattern, ...]
    factor: float  # no first-person cue near the match
    factor_first_person: float  # a first-person cue near the match


@dataclass(frozen=True)
class Dampener:
    dampener_id: str
    patterns: tuple[Pattern, ...]
    before: int
    after: int
    factor: float
    categories: frozenset[DistressCategory]  # empty: every category


@dataclass(frozen=True)
class Lexicon:
    version: str
    escalate_at: float
    review_at: float
    substitutions: Mapping[str, tuple[str, ...]]
    joins: tuple[tuple[tuple[str, ...], str], ...]
    rules: tuple[Rule, ...]
    idioms: tuple[Pattern, ...]
    first_person: Slot
    negators: Slot
    negation_cancellers: Slot
    negation_window: int
    negation_factor: float
    first_person_window: int
    no_first_person_factor: float
    frames: tuple[Frame, ...]
    dampeners: tuple[Dampener, ...]
    # Latin skeletons the de-obfuscated reading may split a run-together word into: every word
    # the patterns use plus ``segment_words`` (short function words); and every pattern stem.
    segment_vocabulary: frozenset[str] = frozenset()
    segment_stems: tuple[str, ...] = ()


class LexiconError(ValueError):
    """The lexicon file breaks its own grammar (raised at load, never while screening)."""


class _Compiler:
    def __init__(self, classes: Mapping[str, Sequence[str]]) -> None:
        self._classes = classes
        self._resolved: dict[str, tuple[str, ...]] = {}
        # Every Latin word and stem a pattern uses: the vocabulary for splitting run-together
        # text in the de-obfuscated reading (``_segment``).
        self.words: set[str] = set()
        self.stems: set[str] = set()

    def _class(self, name: str, seen: tuple[str, ...] = ()) -> tuple[str, ...]:
        if name in self._resolved:
            return self._resolved[name]
        if name not in self._classes:
            raise LexiconError(f"unknown word class @{name}")
        if name in seen:
            raise LexiconError(f"word class @{name} refers to itself")
        out: list[str] = []
        for entry in self._classes[name]:
            entry = str(entry)
            if entry.startswith("@"):
                out.extend(self._class(entry[1:], (*seen, name)))
            else:
                out.append(entry)
        self._resolved[name] = tuple(out)
        return self._resolved[name]

    def slot(self, spec: str) -> Slot:
        if spec.startswith("(") and spec.endswith(")"):
            items = [s for s in spec[1:-1].split("|") if s]
        elif "(" in spec or ")" in spec or "|" in spec:
            raise LexiconError(f"malformed alternatives {spec!r} (no spaces inside ( | ))")
        else:
            items = [spec]
        terms: list[str] = []
        for item in items:
            terms.extend(self._class(item[1:]) if item.startswith("@") else [item])
        exact: set[str] = set()
        prefixes: list[str] = []
        fuzzy: list[str] = []
        for raw in terms:
            strict = raw.startswith("=")
            body = raw[1:] if strict else raw
            prefix = body.endswith("*")
            body = body[:-1] if prefix else body
            words = normalise(body.translate(_DIGITS)).split()
            if len(words) != 1:
                raise LexiconError(f"lexicon term {raw!r} must be one word (use joins)")
            key = skeleton(words[0])
            latin = key.isascii() and key.isalpha()
            if prefix:
                prefixes.append(key)
                if latin and len(key) >= 3:
                    self.stems.add(key)
                continue
            exact.add(key)
            if latin:
                self.words.add(key)
            if not strict and _LATIN.search(key) and len(key) >= FUZZY_MIN_LEN:
                fuzzy.append(key)
        if not exact and not prefixes:
            raise LexiconError(f"empty pattern slot {spec!r}")
        return Slot(frozenset(exact), tuple(prefixes), tuple(fuzzy))

    def pattern(self, text: str) -> Pattern:
        slots: list[Slot] = []
        gaps: list[int] = []
        pending = 0
        for part in str(text).split():
            gap = _GAP.match(part)
            if gap:
                pending = int(gap.group(1))
                continue
            if not slots and pending:
                raise LexiconError(f"pattern {text!r} cannot start with a gap")
            slots.append(self.slot(part))
            gaps.append(pending)
            pending = 0
        if not slots:
            raise LexiconError(f"empty pattern {text!r}")
        return Pattern(tuple(slots), tuple(gaps))

    def patterns(self, raw: object) -> tuple[Pattern, ...]:
        items = [raw] if isinstance(raw, str) else list(raw) if isinstance(raw, list) else []
        if not items:
            raise LexiconError("expected a pattern or a list of patterns")
        return tuple(self.pattern(str(p)) for p in items)


def _category(raw: object) -> DistressCategory:
    try:
        return DistressCategory(str(raw))
    except ValueError:
        raise LexiconError(f"unknown distress category {raw!r}") from None


def _unit(raw: object, what: str) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not 0 < float(raw) <= 1:
        raise LexiconError(f"{what} must be a number in (0, 1]")
    return float(raw)


def parse_lexicon(data: object) -> Lexicon:
    """Compile the lexicon JSON. Every rule is checked here, so a bad edit fails at start-up."""
    if not isinstance(data, dict):
        raise LexiconError("the distress lexicon must be a JSON object")
    comp = _Compiler(
        {str(k): [str(v) for v in vs] for k, vs in dict(data.get("classes") or {}).items()}
    )
    thresholds = dict(data.get("thresholds") or {})
    escalate_at = _unit(thresholds.get("escalate"), "thresholds.escalate")
    review_at = _unit(thresholds.get("review"), "thresholds.review")
    if review_at >= escalate_at:
        raise LexiconError("the review threshold must be below the escalate threshold")
    subs: dict[str, tuple[str, ...]] = {}
    for src, dst in dict(data.get("substitutions") or {}).items():
        subs[skeleton(normalise(str(src)))] = tuple(
            skeleton(t) for t in normalise(str(dst)).split()
        )
    joins: list[tuple[tuple[str, ...], str]] = []
    for src, dst in dict(data.get("joins") or {}).items():
        words = tuple(skeleton(t) for t in normalise(str(src)).split())
        if len(words) < 2:
            raise LexiconError(f"join {src!r} needs at least two words")
        joins.append((words, skeleton(normalise(str(dst)).replace(" ", ""))))
    joins.sort(key=lambda j: -len(j[0]))  # longest first
    rules: list[Rule] = []
    seen: set[str] = set()
    for entry in list(data.get("rules") or []):
        if not isinstance(entry, dict):
            raise LexiconError("each rule must be an object")
        rule_id = str(entry.get("id", ""))
        if not rule_id or rule_id in seen:
            raise LexiconError(f"rule id {rule_id!r} is missing or repeated")
        seen.add(rule_id)
        if ("p" in entry) == ("all" in entry):
            raise LexiconError(f"rule {rule_id} needs exactly one of 'p' or 'all'")
        patterns = comp.patterns(entry["p"] if "p" in entry else entry["all"])
        if "all" in entry and len(patterns) < 2:
            raise LexiconError(f"rule {rule_id}: 'all' needs two or more patterns")
        rules.append(
            Rule(
                rule_id=rule_id,
                category=_category(entry.get("cat")),
                weight=_unit(entry.get("w"), f"rule {rule_id} weight"),
                patterns=patterns,
                within=int(entry.get("within", 8)),
                negatable=bool(entry.get("neg", True)),
                needs_first_person=bool(entry.get("fp", False)),
                skip=frozenset(str(s) for s in entry.get("skip", [])),
            )
        )
    if not rules:
        raise LexiconError("the distress lexicon has no rules")
    mods = dict(data.get("modifiers") or {})
    frames = tuple(
        Frame(
            frame_id=str(f["id"]),
            patterns=comp.patterns(f["p"]),
            factor=_unit(f.get("factor"), "frame factor"),
            factor_first_person=_unit(f.get("factor_first_person"), "frame factor"),
        )
        for f in list(data.get("frames") or [])
    )
    dampeners = tuple(
        Dampener(
            dampener_id=str(d["id"]),
            patterns=comp.patterns(d["p"]),
            before=int(d.get("before", d.get("window", 6))),
            after=int(d.get("after", d.get("window", 6))),
            factor=_unit(d.get("factor"), "dampener factor"),
            categories=frozenset(_category(c) for c in d.get("cats", [])),
        )
        for d in list(data.get("dampeners") or [])
    )
    idioms = tuple(comp.pattern(str(p)) for p in list(data.get("idioms") or []))
    first_person = comp.slot("@FIRST_PERSON")
    negators = comp.slot("@NEGATOR")
    cancellers = comp.slot("@NEGATION_CANCEL")
    segment_words = {
        skeleton(w) for t in data.get("segment_words", []) for w in normalise(str(t)).split()
    }
    # Substitution keys (``im``, ``dont``) and join parts (``my``, ``self``) are words too.
    segment_words |= {k for k in subs if k.isascii() and k.isalpha()}
    segment_words |= {w for parts, _ in joins for w in parts if w.isascii() and w.isalpha()}
    return Lexicon(
        version=str(data.get("version", "")),
        escalate_at=escalate_at,
        review_at=review_at,
        substitutions=subs,
        joins=tuple(joins),
        rules=tuple(rules),
        idioms=idioms,
        first_person=first_person,
        negators=negators,
        negation_cancellers=cancellers,
        negation_window=int(mods.get("negation_window", 3)),
        negation_factor=_unit(mods.get("negation_factor"), "negation_factor"),
        first_person_window=int(mods.get("first_person_window", 6)),
        no_first_person_factor=_unit(mods.get("no_first_person_factor"), "no_first_person_factor"),
        frames=frames,
        dampeners=dampeners,
        segment_vocabulary=frozenset(comp.words | segment_words),
        segment_stems=tuple(sorted(comp.stems, key=lambda s: (-len(s), s))),
    )


# --------------------------------------------------------------------------------- classifier

SEGMENT_MIN_LEN = 9  # only a Latin token this long is tried as run-together words
_SEGMENT_MAX_PIECE = 20
_STEM_SUFFIX = 3  # a piece may be a pattern stem plus up to this many letters (``disapear+ed``)


def _segment(token: str, lexicon: Lexicon) -> list[str]:
    """Split one run-together normalised Latin token (``pleasedonttellanyone``) into the fewest
    pieces whose skeletons are known words, or leave it whole when it is itself a known word or
    cannot be split completely."""
    vocab, stems = lexicon.segment_vocabulary, lexicon.segment_stems

    def cost(piece: str) -> float:
        """2 for a known word, 5 for a stem plus a short ending, 0 for unknown; one more when
        the piece starts with a doubled letter (``dont|tell``, not ``don|ttell``)."""
        if len(piece) == 1:
            return 2.0 if piece in _ONE_LETTER_WORDS else 0.0
        key = skeleton(piece)
        stem = any(key.startswith(s) and len(key) - len(s) <= _STEM_SUFFIX for s in stems)
        base = 2.0 if key in vocab else 5.0 if stem else 0.0
        return base + 1.0 if base and piece[0] == piece[1] else base

    if len(token) < SEGMENT_MIN_LEN or not (token.isascii() and token.isalpha()) or cost(token):
        return [token]

    n = len(token)
    best: list[tuple[float, int] | None] = [(0.0, 0), *([None] * n)]  # (cost, start of last)
    for end in range(1, n + 1):
        for start in range(max(0, end - _SEGMENT_MAX_PIECE), end):
            prev = best[start]
            step = cost(token[start:end]) if prev is not None else 0.0
            if prev is None or not step:
                continue
            cand = (prev[0] + step, start)
            cur = best[end]
            if cur is None or cand[0] < cur[0]:
                best[end] = cand
    if best[n] is None:
        return [token]
    pieces: list[str] = []
    end = n
    while end > 0:
        cell = best[end]
        if cell is None:  # unreachable: every cell on the back-trace was reached
            return [token]
        pieces.append(token[cell[1] : end])
        end = cell[1]
    return pieces[::-1]


def tokenize(
    text: str, lexicon: Lexicon, *, deobfuscated: bool = False, keep_word_before: bool = False
) -> list[str]:
    """The classifier's token stream for ``text`` (steps 1-3 of the module docstring); with
    ``deobfuscated``, the token stream of its de-obfuscated reading (step 0)."""
    if deobfuscated:
        text = deobfuscate(text)
    words = normalise(text.translate(_DIGITS)).split()
    if deobfuscated:
        words = _join_spelled_out(words, keep_word_before=keep_word_before)
        words = [piece for word in words for piece in _segment(word, lexicon)]
    raw = [skeleton(t) for t in words]
    subbed: list[str] = []
    for tok in raw:
        subbed.extend(lexicon.substitutions.get(tok, (tok,)))
    out: list[str] = []
    i = 0
    while i < len(subbed):
        for parts, joined in lexicon.joins:
            if tuple(subbed[i : i + len(parts)]) == parts:
                out.append(joined)
                i += len(parts)
                break
        else:
            out.append(subbed[i])
            i += 1
    return out


def _spans(patterns: Iterable[Pattern], toks: Sequence[str]) -> list[tuple[int, int]]:
    return [(s, e) for p in patterns for s, e, _ in p.find(toks)]


def _near(spans: Iterable[tuple[int, int]], lo: int, hi: int) -> bool:
    return any(s < hi and e > lo for s, e in spans)


def _combine(evidence: Sequence[Evidence]) -> float:
    """Noisy-OR over *independent* evidence: strongest first, and a rule whose span overlaps one
    already counted adds nothing (two rules reading the same words are one piece of evidence)."""
    miss = 1.0
    used: list[tuple[int, int]] = []
    for ev in sorted(evidence, key=lambda e: (-e.weight, e.start, e.rule_id)):
        if _near(used, ev.start, ev.end):
            continue
        used.append((ev.start, ev.end))
        miss *= 1.0 - ev.weight
    return round(1.0 - miss, 6)


def _strength(result: DistressResult) -> tuple[int, float]:
    """Sort key: the most urgent decision first, then the highest category score."""
    return (DECISION_ORDER[result.decision], -max(result.scores.values()))


class LexiconDistressClassifier:
    """The baseline ``DistressClassifier``: a compiled lexicon, safe to share between threads."""

    def __init__(self, lexicon: Lexicon) -> None:
        self._lex = lexicon
        self.name = f"lexicon-baseline/{lexicon.version}"

    @property
    def lexicon(self) -> Lexicon:
        return self._lex

    def classify(self, text: str) -> DistressResult:
        """Read ``text`` as written and, where they differ, in its de-obfuscated readings (step
        0); return the strongest reading. Extra readings can only add a signal, never remove one.
        Evidence token spans refer to the reading returned (``deobfuscated`` in ``flags``)."""
        lex = self._lex
        plain = tokenize(text, lex)
        result = self._classify_tokens(plain, ())
        seen = [plain]
        for keep in (False, True):
            toks = tokenize(text, lex, deobfuscated=True, keep_word_before=keep)
            if toks in seen:
                continue
            seen.append(toks)
            other = self._classify_tokens(toks, ("deobfuscated",))
            if _strength(other) < _strength(result):
                result = other
        return result

    def _classify_tokens(self, toks: list[str], flags: tuple[str, ...]) -> DistressResult:
        lex = self._lex
        if len(toks) > MAX_TOKENS:
            toks, flags = toks[:MAX_TOKENS], (*flags, "truncated")
        fp_at = [i for i, t in enumerate(toks) if lex.first_person.matches(t)]
        idioms = _spans(lex.idioms, toks)
        frames = [f for f in lex.frames if _spans(f.patterns, toks)]
        damp_spans = {d.dampener_id: _spans(d.patterns, toks) for d in lex.dampeners}

        best: dict[str, Evidence] = {}
        for rule in lex.rules:
            for start, end, matched in self._instances(rule, toks):
                # An idiom removes a match only when it covers a word the match read, not a
                # word skipped over (``13 saal ki sister ki shaadi ... older man``).
                if any(s <= i < e for s, e in idioms for i in matched):
                    continue
                ev = self._weigh(rule, toks, start, end, matched, fp_at, frames, damp_spans)
                held = best.get(rule.rule_id)
                if held is None or ev.weight > held.weight:
                    best[rule.rule_id] = ev
        evidence = tuple(sorted(best.values(), key=lambda e: (e.start, e.rule_id)))
        scores = {
            cat: _combine([e for e in evidence if e.category is cat]) for cat in DistressCategory
        }
        flagged = sorted(
            (c for c in DistressCategory if scores[c] >= lex.review_at),
            key=lambda c: (
                -scores[c],
                PRIORITY_ORDER[CATEGORY_PRIORITY[CONCERN_CATEGORY[c]]],
                c.value,
            ),
        )
        top = max(scores.values())
        decision = (
            Decision.ESCALATE
            if top >= lex.escalate_at
            else Decision.REVIEW if top >= lex.review_at else Decision.NONE
        )
        return DistressResult(
            decision=decision,
            scores=scores,
            categories=tuple(flagged),
            evidence=evidence,
            classifier=self.name,
            flags=flags,
        )

    @staticmethod
    def _instances(rule: Rule, toks: Sequence[str]) -> list[tuple[int, int, frozenset[int]]]:
        first = rule.patterns[0].find(toks)
        if len(rule.patterns) == 1:
            return first
        others = [p.find(toks) for p in rule.patterns[1:]]
        out: list[tuple[int, int, frozenset[int]]] = []
        for s, e, got in first:
            lo, hi, used = s, e, set(got)
            for found in others:
                near = [
                    (s2, e2, g2)
                    for s2, e2, g2 in found
                    if max(e, e2) - min(s, s2) <= rule.within + (e - s) + (e2 - s2)
                    and (s2 >= e or e2 <= s or not (g2 & got))
                ]
                if not near:
                    break
                s2, e2, g2 = min(near, key=lambda m: abs(m[0] - s))
                lo, hi = min(lo, s2), max(hi, e2)
                used |= g2
            else:
                out.append((lo, hi, frozenset(used)))
        return out

    def _weigh(
        self,
        rule: Rule,
        toks: Sequence[str],
        start: int,
        end: int,
        matched: frozenset[int],
        fp_at: Sequence[int],
        frames: Sequence[Frame],
        damp_spans: Mapping[str, list[tuple[int, int]]],
    ) -> Evidence:
        lex = self._lex
        weight = rule.weight
        mods: list[str] = []
        w = lex.first_person_window
        first_person = any(start - w <= i < end + w for i in fp_at)
        if rule.negatable:
            window = [
                i
                for i in range(max(0, start - lex.negation_window), end)
                if i not in matched and lex.negators.matches(toks[i])
            ]
            cancelled = any(
                lex.negation_cancellers.matches(toks[i])
                for i in range(max(0, start - lex.negation_window), min(len(toks), end + 2))
            )
            if window and not cancelled:
                weight *= lex.negation_factor
                mods.append("negated")
        if rule.needs_first_person and not first_person:
            weight *= lex.no_first_person_factor
            mods.append("no_first_person")
        frames = [f for f in frames if f"{f.frame_id}_frame" not in rule.skip]
        if frames:
            factor = min(f.factor_first_person if first_person else f.factor for f in frames)
            weight *= factor
            mods.extend(f"{f.frame_id}_frame" for f in frames)
        for d in lex.dampeners:
            if d.categories and rule.category not in d.categories:
                continue
            if d.dampener_id in rule.skip:
                continue
            if _near(damp_spans[d.dampener_id], start - d.before, end + d.after):
                weight *= d.factor
                mods.append(d.dampener_id)
        return Evidence(
            rule_id=rule.rule_id,
            category=rule.category,
            start=start,
            end=end,
            weight=weight,
            modifiers=tuple(mods),
        )


def load_lexicon(path: Path = LEXICON_PATH) -> Lexicon:
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    return parse_lexicon(raw)


@lru_cache(maxsize=1)
def default_classifier() -> LexiconDistressClassifier:
    """The shipped baseline (compiled once per process)."""
    return LexiconDistressClassifier(load_lexicon())
