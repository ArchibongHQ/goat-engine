"""LLM reader — deterministic grounding check (in code, NOT a second LLM).

Rule (C2 pattern, plan §C2 research §4.7 — the banking-ops pattern,
adapted to a per-leg evidence block): every odd, code, confidence %,
date, team name and fixture in the reader's reason must occur
verbatim in that leg's frozen evidence block. A reason citing a
number or a team that is not in the block fails automatically.

How it works (hardened 1 Dec 2026 after the review found bypasses):
  * Both reason and evidence are normalised first (NFKC, zero-width
    / format characters stripped, spaces before "%" removed) so
    smuggling a number in an alternate spelling fails.
  * Numbers are compared as canonicalised TOKENS against token sets
    extracted from the evidence — never as substrings. "1.5" and
    "1.50" are the same number; "9.9" is not "1.50", and "1.50"
    does not match inside "11.50".
  * Odds are ANY decimal (``\\d+\\.\\d+``), not just 2dp — a false
    price written as 9.9 or 9.999 is caught.
  * Codes are 6-char alphanumerics containing at least one digit,
    compared case-insensitively. Six-letter words (LEAGUE, MARKET)
    are not codes.
  * Dates are checked in ISO, DD/MM/YYYY and written-month forms;
    a date in any form must be in the evidence.
  * Team/fixture names are checked as capitalised phrases (runs of
    >=2 capitalised words, name particles allowed): every such
    phrase in the reason must occur word-bounded in the evidence.
    The old free-form fixture regex is gone — it was wrong in both
    directions (missed mid-sentence fixtures, swallowed prose).
  * Board teams are checked word-bounded and case-insensitively.

On failure the reader gets ONE correction turn (the failures are
listed verbatim), then the leg keeps its deterministic verdict and
the failure is recorded (``reader_grounding_failed``). The check is
fail-closed: anything it cannot verify is treated as ungrounded.

What the check does and does not prove
---------------------------------------
It catches the model's own fabrications, distortions and
misattributions (invented odds/codes/percentages, invented teams).
It does NOT catch a poisoned or stale source — that is the
pipeline's job (the evidence block is built only from the
deterministic engine's own artifacts, and is date-bound). It does
NOT check semantics: a true number in the wrong context passes,
and a citation is existence-checked, never semantically checked
against the reason. Spelled-out numbers ("fifty-eight percent")
are not checked — the grounded-fact rule (§ below) is the backstop
for decisions that matter.
"""
from __future__ import annotations

import re
import unicodedata

# Any decimal is a price/rate claim (not just 2dp).
_DECIMAL_RE = re.compile(r"\b\d+\.\d+\b")
_PERCENT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%")
_CODE_RE = re.compile(r"\b[A-Za-z0-9]{6}\b")
_DATE_ISO_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_DATE_SLASH_RE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b")
_MONTHS = ("january", "february", "march", "april", "may", "june",
           "july", "august", "september", "october", "november",
           "december")
_DATE_WORD_RE = re.compile(
    r"\b(?:\d{1,2}\s+(?:" + "|".join(_MONTHS) + r")\s+\d{4}|"
    r"(?:" + "|".join(_MONTHS) + r")\s+\d{1,2},?\s+\d{4})\b",
    re.IGNORECASE)

_ZERO_WIDTH = (" ", "‌", "‍", "﻿", "⁠", "᠎")
_ZERO_WIDTH = ("​", "‌", "‍", "﻿", "⁠", "᠎")
# Sentence words that never belong to a team/fixture name: they break a
# capitalised run instead of starting one ("The LEAGUE table ..." must
# not be read as the phrase "The LEAGUE").
_SENTENCE_WORDS = frozenset({
    "the", "a", "an", "this", "that", "it", "there", "here", "no",
    "yes", "if", "but", "and", "or", "so", "when", "while", "because",
})
_NAME_PARTICLES = frozenset({
    "de", "do", "der", "den", "van", "von", "v", "al", "el", "la",
    "di", "du", "&",
})


class GroundingResult:
    def __init__(self, passed, failures):
        self.passed = passed
        self.failures = failures  # list of human-readable strings

    def __bool__(self):
        return self.passed


def _normalise(text):
    """NFKC + strip zero-width/format chars + collapse spaces
    before "%". Applied to BOTH sides before any comparison."""
    text = unicodedata.normalize("NFKC", text or "")
    for ch in _ZERO_WIDTH:
        text = text.replace(ch, "")
    text = text.replace(" ", " ")
    text = re.sub(r"\s+%", "%", text)
    return text


def _canonical_decimal(token):
    """Strip trailing zeros so 1.50 == 1.5 == 1.500. "9.9" stays 9.9."""
    if "." in token:
        token = token.rstrip("0").rstrip(".")
    return token


def _word_padded(text):
    """Lowercased text with punctuation -> spaces, padded with a
    space on both ends, for word-bounded substring checks."""
    lowered = _normalise(text).lower()
    lowered = re.sub(r"[^a-z0-9]+", " ", lowered)
    return " %s " % lowered.strip()


def _evidence_tokens(evidence):
    """Token sets extracted from the normalised evidence block."""
    text = _normalise(evidence)
    decimals = {_canonical_decimal(t) for t in _DECIMAL_RE.findall(text)}
    percents = set()
    for token in _PERCENT_RE.findall(text):
        number = token.rstrip("%")
        percents.add("%s%%" % _canonical_decimal(number))
    codes = {t.upper() for t in _CODE_RE.findall(text)
             if any(ch.isdigit() for ch in t)}
    dates = set()
    for pattern in (_DATE_ISO_RE, _DATE_SLASH_RE, _DATE_WORD_RE):
        dates.update(m.lower() for m in pattern.findall(text))
    return {
        "decimals": decimals,
        "percents": percents,
        "codes": codes,
        "dates": dates,
        "padded": _word_padded(text),
    }


def _capitalised_phrases(text):
    """Maximal runs of >=2 capitalised words (name particles
    allowed inside a run). A run is a phrase that must be in the
    evidence if the reason uses it."""
    words = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ'’\-]+|\d+(?:\.\d+)?|[^\w\s]",
                       _normalise(text))
    phrases = []
    run = []

    def flush():
        if len(run) >= 2:
            phrases.append(" ".join(run))
        run.clear()

    for word in words:
        lowered = word.lower()
        if lowered in _SENTENCE_WORDS:
            flush()
        elif word and word[0].isupper():
            run.append(word)
        elif lowered in _NAME_PARTICLES and run:
            run.append(word)
        else:
            flush()
    flush()
    return phrases


def check_grounding(reason, evidence, team_names):
    """Verify ``reason`` against the leg's frozen ``evidence`` block.

    ``team_names`` is the board's team set. Returns a
    :class:`GroundingResult`. Every failure names the offending
    token, so the correction turn can quote it back to the model.
    """
    failures = []
    reason = _normalise(reason or "")
    tokens = _evidence_tokens(evidence)

    for token in _DECIMAL_RE.findall(reason):
        if _canonical_decimal(token) not in tokens["decimals"]:
            failures.append("odds %s not in evidence" % token)
    for token in _PERCENT_RE.findall(reason):
        number = token.rstrip("%")
        if ("%s%%" % _canonical_decimal(number)) not in tokens["percents"]:
            failures.append("percentage %s not in evidence" % token)
    for token in _CODE_RE.findall(reason):
        if not any(ch.isdigit() for ch in token):
            continue  # a six-letter word, not a booking code
        if token.upper() not in tokens["codes"]:
            failures.append("code %s not in evidence" % token)
    for pattern, label in ((_DATE_ISO_RE, "date"),
                           (_DATE_SLASH_RE, "date"),
                           (_DATE_WORD_RE, "date")):
        for token in pattern.findall(reason):
            if token.lower() not in tokens["dates"]:
                failures.append("%s %s not in evidence" % (label, token))

    # Capitalised phrases (>=2 words): team/fixture/market names.
    for phrase in _capitalised_phrases(reason):
        needle = " %s " % re.sub(r"[^a-z0-9]+", " ",
                                 phrase.lower()).strip()
        needle = re.sub(r"\s+", " ", needle)
        if needle.strip() and needle not in tokens["padded"]:
            failures.append("phrase %r not in evidence" % phrase)

    # Board teams, word-bounded and case-insensitive.
    reason_padded = _word_padded(reason)
    for team in sorted(team_names or (), key=len, reverse=True):
        if len(team) < 4:
            continue
        needle = " %s " % re.sub(r"[^a-z0-9]+", " ",
                                 team.lower()).strip()
        needle = re.sub(r"\s+", " ", needle)
        if needle.strip() in reason_padded and needle not in tokens["padded"]:
            failures.append("team %r not in evidence" % team)

    return GroundingResult(not failures, failures)


def grounded_fact_count(reason, evidence, team_names):
    """How many checkable facts in ``reason`` are verified against
    the evidence (decimals, percentages, codes, dates, capitalised
    phrases present in the block). A VETO or DOWNGRADE must cite at
    least one — a judgement with no verifiable fact in it is not
    auditable and is rejected."""
    reason = _normalise(reason or "")
    tokens = _evidence_tokens(evidence)
    count = 0
    for token in _DECIMAL_RE.findall(reason):
        if _canonical_decimal(token) in tokens["decimals"]:
            count += 1
    for token in _PERCENT_RE.findall(reason):
        number = token.rstrip("%")
        if ("%s%%" % _canonical_decimal(number)) in tokens["percents"]:
            count += 1
    for token in _CODE_RE.findall(reason):
        if any(ch.isdigit() for ch in token) \
                and token.upper() in tokens["codes"]:
            count += 1
    for pattern in (_DATE_ISO_RE, _DATE_SLASH_RE, _DATE_WORD_RE):
        for token in pattern.findall(reason):
            if token.lower() in tokens["dates"]:
                count += 1
    for phrase in _capitalised_phrases(reason):
        needle = " %s " % re.sub(r"[^a-z0-9]+", " ",
                                 phrase.lower()).strip()
        needle = re.sub(r"\s+", " ", needle)
        if needle.strip() and needle in tokens["padded"]:
            count += 1
    return count


def correction_prompt(failures):
    """The one correction turn: tell the model exactly what failed."""
    return (
        "Your previous reply failed the deterministic grounding check. "
        "Do not invent numbers. Rewrite the reply using ONLY facts "
        "that appear verbatim in the evidence block below. Failures:\n"
        + "\n".join("- " + f for f in failures)
        + "\nIf a fact is not in the evidence block, omit it.")


def validation_correction_prompt(failures):
    """The one correction turn for a SCHEMA failure (not a grounding
    failure): the reply was not a valid decision object."""
    return (
        "Your previous reply failed the deterministic schema check — "
        "it was not a valid decision object. Reply with exactly one "
        "JSON object and nothing else: {\"eventId\": \"sr:match:...\", "
        "\"decision\": \"KEEP\"|\"DOWNGRADE\"|\"VETO\", \"haircut\": "
        "0|5|10|15, \"reason\": \"...\", \"citations\": [\"V1\", ...]}. "
        "Failures:\n"
        + "\n".join("- " + f for f in failures))
