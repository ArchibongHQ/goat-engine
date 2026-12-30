#!/usr/bin/env python3
"""Directive registry checker and lane brief lint.

Solution S1 permanent control, repaired after lane 243 review. A lane
brief that summarises a directive instead of quoting the registry row
fails before dispatch. Exact rows quote the whole recorded directive.
Partial rows quote an exact fragment and name what it does not cover.
Unknown rows carry no wording as Peter words; the brief must copy the
recorded substance line from the row, labelled not Peter words, so the
summary cannot become the directive on the unknown path. Any Peter
mention, in any case, joined full-name shape or surname alone,
outside an exact
validated quote line for a cited row, an exact recorded substance
line or an exact artefact field line refuses unless it sits inside
cited exact words, so attribution shapes the word list never named
still refuse, including attribution split across lines. Structural
field values are shape validated and scanned like any other line, so
a registry, plan or Gstack line cannot hide attribution or a cap
behind its label. A cap, ceiling, floor, limit or quota stated
outside an exact quote line, in digits or spelled numbers, joined
across lines, routes to the S4 invented-rule detector (lane 234)
and refuses until an S4 clearance line binds that exact cap text to
a cited row, a clearance record path and that record sha256. One
clearance clears one distinct cap shape only when its bound cap text
equals the full stated cap exactly; substring, truncated or extended
bound text refuses, any remainder in the bound text is scanned and
refused, and a clearance naming no stated cap, or naming several
caps in one line, refuses. The lint
checks clearance shape only; the coordinator must verify at
dispatch that the record exists, its hash matches and its content
actually clears the stated cap, or the brief is not cleared. A
clearance line the brief author writes with no record and hash is
self-signed and refuses. Cap detection is a word list and stays a
named limit: novel wording for the same rule is owned by S4 diff
review, never by this lint alone. Slash forms such as 2 legs/league
and count-is forms such as per-league leg count is two pass here
and stay S4 diff review territory under that same named limit.
S7 plan-first fields join the same lint: plan path, plan-first status
and the five Gstack proof fields. New tasks fail on missing Gstack
fields; backfilled lanes keep historical missing marked as missing.
Those fields and the plan path are shape only in this lint: fake
values and a nonexistent plan path pass here. The boundary is named,
not hidden: dispatch wiring in the same merge train must verify the
plan file exists and record brief, registry and plan hashes, and
check Gstack evidence pointers against the plan check-in, or the S7
fields are decoration and dispatch must not claim them as proof.
Semantic limit, named: this lint cannot judge a summary that
contradicts the quote it sits under. Coordinator artefact
verification and the S3 directive matrix gate own that check. Where
summary and quote disagree, the quote wins and the disagreement is
reported, never silently resolved in favour of the summary.

Brief contract, one block per cited row:

    Registry rows: D21, D04, D01
    Plan-first status: new
    Plan: ~/workspace/plans/2026-12-25-example/PLAN.md
    Gstack router start: <route taken>
    Gstack session identifier: <identifier>
    Gstack agents digest read: <evidence>
    Gstack review before finishing: <reviewer or record>
    Gstack closing telemetry: <record>
    > [D21 exact] "exact Peter words from the registry"
    > [D04 partial] "exact fragment" Quote covers: <what it does not cover>
    > [D01 verbatim unknown] Unknown verbatim. Recorded substance only, not Peter words.
    Recorded substance (D01, not Peter words): <verbatim_note copied exactly>
    Artefact field (D21): <artefact_field copied from the registry row>
    Summary (non-authoritative): <lane summary, never a substitute>
    S4 invented-rule detector: cleared, rule traces to D21, cap: "<exact cap text>", record: <path>, sha256: <64 hex>
    (one clearance line per distinct cap stated outside a quote)

Registry validation is strict, lane 803. Exact top level and row
field sets, the row set D01 to D37 in order, duplicate json keys
refused at load, duplicate identifiers and duplicate quotes named,
and verbatim_sha256 recomputed from the exact words on exact and
partial rows. Unknown rows carry null words and a null hash, so a
reconstructed wording cannot hide under a source hash. Counts and
the named unknown rows are pinned in tests, not in the validator,
so a future verbatim recovery with proof can move a row without a
validator edit. Any registry byte change moves the registry file
hash; the merge record names the new hash and the S4 pin re-pins
in its own slot after S1, serial order preserved.

Attestation boundary, lane 823. This validator proves internal
consistency only, never source attestation. Changing exact words
together with their recomputed hash, or changing the authority
rule text to any other non-empty text, passes here by design.
Source truth rests on the reviewed registry file hash named in
the merge record, the S4 re-pin after S1, and dispatch hash
recording. A caller that lints against an unpinned registry copy
proves nothing about Peter words. Pass lines therefore claim
internal consistency only, source attestation not claimed, beside
dispatch proof not claimed. Unknown rows must carry exact words
null exactly: empty or whitespace wording refuses, because the
recorded claim is null, not blank. Non-empty text means visible
content, lane 830: whitespace plus invisible format characters
(zero-width space, joiner and non-joiner, word joiner, byte order
mark and their format kin) alone refuse on exact and partial
words, authority, row text, quote_covers and recovery places,
even beside a recomputed hash, while real wording containing
those characters inside visible text passes byte exact. Resource
caps are named local checker bounds, not directive rules: every
free text field at most 100000 characters, quote_covers included,
recovery places at most 128 entries of at most 2048 characters
each, distinct after normalising trailing space, non-breaking
space and invisible variants for duplicate detection only, stored
values byte exact, recovery priority at most 1000000. Duplicate
recovery priorities are lawful ties and pass. The generated stamp
reads a real YYYY-MM-DD date with Nigerian time, WAT or
Africa/Lagos, optionally with a real HH:MM or HH:MM:SS time by
space, comma or ISO T separator and a WAT, Nigerian time,
Africa/Lagos or +01 offset zone, optionally a lane suffix; any
other zone or remainder refuses, and a stamp in the future
against the host clock read at the fixed +01 Nigerian offset
refuses. The free text date field and date_iso agreement beyond
non-empty text and a real date_iso is not validated here; that
agreement is a named
limit owned by the registry reader and the merge record.

Dispatch wiring: the coordinator writes each brief to a file in the
lane plan folder before spawn, runs this lint, records the pass line
plus brief and registry hashes with Nigerian time in the plan
check-in, and the spawn message carries the brief path and hashes.
The lane verifies both hashes first. A failing lint means no spawn
and the refusal is recorded in the plan. Follow-up and replacement
briefs use the same step. This repository lint checks field shape;
the coordinator checks plan file existence and hashes, so repository
tests never depend on home plan folders. Until that wiring lands in
the same merge train with a live refusal proof, this is an isolated
checker: a merge record for it must say dispatch proof is not
claimed, and nobody may read a lint pass as a dispatch gate.

Usage:
    brief_lint.py [--registry PATH] BRIEF.md
    brief_lint.py --check-registry [--registry PATH]
    brief_lint.py --render-md [--registry PATH]

Exit 0 pass, 1 lint failures named, 2 usage or read error.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
import unicodedata

DEFAULT_REGISTRY = pathlib.Path(__file__).resolve().parent.parent / "docs" / "directive-registry.json"
UNKNOWN_DECLARATION = "Unknown verbatim. Recorded substance only, not Peter words."
REGISTRY_SCHEMA = "directive-registry-v1"
TOP_LEVEL_FIELDS = ("schema", "generated_at_wat", "authority_rule", "rows")
# D24 to D26 added 29 Dec 2026 on Peter approval of exact words.
# D27 to D30 added 30 Dec 2026 on Peter adopting rows 2 to 5 packet.
# D31 added 30 Dec 2026 on Peter Option A confirmation.
# D32 added 30 Dec 2026 on Peter approving all recommendations.
# D33 is the signed final below clean floor row landed on main
# as D24 and renumbered when rows D24 to D32 landed.
EXPECTED_ROW_IDS = tuple(f"D{n:02d}" for n in range(1, 38))
# Exact field set, lane 803. A row carrying an invented field, or
# missing a named one, refuses. verbatim_sha256 binds exact and
# partial wording to its recomputed hash; unknown rows carry null
# words and a null hash, so no source is claimed where none was
# recovered and no wording can be reconstructed under a hash.
REQUIRED_ROW_FIELDS = (
    "id", "directive_summary", "summary_authoritative", "exact_peter_words",
    "verbatim_sha256", "verbatim_status", "verbatim_note",
    "verbatim_source", "quote_covers", "date", "date_iso", "source",
    "scope", "scope_source", "artefact_field", "board_reflection_evidence",
    "acceptance_test_replay", "status", "owner", "superseded_by",
    "supersedes", "recovery_priority", "recovery_places_checked",
)
NON_EMPTY_TEXT_FIELDS = (
    "directive_summary", "verbatim_note", "verbatim_source", "date",
    "source", "scope", "scope_source", "artefact_field",
    "board_reflection_evidence", "acceptance_test_replay", "status",
    "owner",
)
GSTACK_FIELDS = (
    "Gstack router start",
    "Gstack session identifier",
    "Gstack agents digest read",
    "Gstack review before finishing",
    "Gstack closing telemetry",
)
MISSING_VALUES = {"", "missing", "owed", "none", "unknown", "n/a", "tbd"}
# Named local checker resource bounds, lane 823. These caps refuse
# absurd inputs by name; they are not directive rules and no shipped
# row sits near them. Duplicate recovery priorities are lawful ties.
MAX_TEXT_FIELD_CHARS = 100000
MAX_RECOVERY_PLACES = 128
MAX_RECOVERY_PLACE_CHARS = 2048
MAX_RECOVERY_PRIORITY = 1000000
# Invisible-only text is empty text, lane 830. Ordinary strip keeps
# zero-width and format characters, so an invisible-only quote with
# a recomputed hash passed as non-empty. The helper below decides
# emptiness on visible content only; stored wording is never
# rewritten, so real text containing these characters inside
# visible wording stays byte exact and hash exact.
_INVISIBLE_EXTRA = frozenset("\u034f\u180e\u115f\u1160\u17b4\u17b5")


def _is_invisible(char: str) -> bool:
    return char.isspace() or char in _INVISIBLE_EXTRA \
        or unicodedata.category(char) == "Cf"


def _has_visible_content(value: str) -> bool:
    return any(not _is_invisible(char) for char in value)


def _place_key(place: str) -> str:
    # Duplicate detection only: invisible characters read as space
    # and whitespace runs collapse, so trailing-space, non-breaking
    # space and zero-width variants of one place refuse as one
    # place checked twice. The stored entry stays byte exact.
    spaced = "".join(" " if _is_invisible(char) else char
                     for char in place)
    return " ".join(spaced.split())


# Generated stamp exact shape, lane 830. The shipped producer form
# is a real date plus Nigerian time plus a lane suffix. Timed forms
# take space, comma or ISO T separators and only Nigerian zone
# spellings or the fixed +01 offset; any other zone or remainder
# refuses instead of riding unvalidated behind a real date.
_GENERATED_STAMP = re.compile(
    r"^(\d{4}-\d{2}-\d{2})"
    r"(?: (?:Nigerian time|WAT|Africa/Lagos)"
    r"|(?:T| |, )(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?"
    r"(?: (?:WAT|Nigerian time|Africa/Lagos)"
    r"| ?\+01(?::00|00)?))"
    r"(?:, lane \d+)?$")
_NIGERIAN_OFFSET = datetime.timezone(datetime.timedelta(hours=1))


def _generated_stamp_failure(stamp: str) -> str | None:
    match = _GENERATED_STAMP.match(stamp)
    if not match:
        return ("registry: field generated_at_wat must read a real "
                "YYYY-MM-DD date with Nigerian time, WAT or "
                "Africa/Lagos, optionally a real HH:MM[:SS] time "
                "and a WAT, Nigerian time, Africa/Lagos or +01 "
                "zone, optionally a lane suffix; any other zone "
                "or remainder refuses")
    try:
        day = datetime.date.fromisoformat(match.group(1))
        if day.isoformat() != match.group(1):
            raise ValueError
        hour, minute, second = match.group(2), match.group(3), \
            match.group(4)
        fraction = (match.group(5) or "")[:6].ljust(6, "0")
        moment = datetime.datetime(
            day.year, day.month, day.day,
            int(hour or 0), int(minute or 0), int(second or 0),
            int(fraction), tzinfo=_NIGERIAN_OFFSET)
    except ValueError:
        return ("registry: field generated_at_wat must carry a real "
                "date and a real time of day")
    now = datetime.datetime.now(_NIGERIAN_OFFSET)
    if hour is None:
        future = day > now.date()
    else:
        future = moment > now
    if future:
        return ("registry: field generated_at_wat is in the future "
                "against the host clock read at the fixed +01 "
                "Nigerian offset; a generated stamp cannot postdate "
                "its generation")
    return None


PETER_MENTION = re.compile(r"\b(?:peter(?:archibong)?|archibong)\b",
                           re.IGNORECASE)
_NUMBER_WORD = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|"
    r"twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|"
    r"nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"hundred|thousand)")
NUMBER = (r"(?:\d+(?:\.\d+)?|" + _NUMBER_WORD +
          r"(?:[- ]" + _NUMBER_WORD + r")?)")
# Quantity also covers the vague counts a cap hides behind: a dozen,
# a pair, a handful, couple.
QUANTITY = (r"(?:\d+(?:\.\d+)?|" + _NUMBER_WORD +
            r"(?:[- ]" + _NUMBER_WORD + r")?|"
            r"(?:a\s+)?(?:dozen|pair|handful)|couple)")
_RULE_NOUN = r"(?:legs?|picks?|fixtures?|selections?|codes?|slips?|odds)"
# Lawful contexts narrowed by name so ordinary proof wording does not
# route to S4: floor plan, cap table, maximum load, limit of
# liability, load limit. A rule written in those exact words is novel
# wording and stays S4 diff review territory, the named word-list
# limit in the module docstring.
_CAP_KEYWORD = (r"(?:at[\s-]+most|no[\s-]+more[\s-]+than|"
                r"not[\s-]+more[\s-]+than|never[\s-]+more[\s-]+than|"
                r"maximum(?!\s+load\b)|max|minimum|min|"
                r"cap(?!\s+table\b)|capped|"
                r"ceiling|floor(?!\s+plan\b)|"
                r"(?<!load\s)limit(?!\s+of\s+liability\b)|limited|quota|"
                r"exceed|exceeds|exceeding)")
_RULE_UNIT = r"(?:league|fixture|match)"
# Connector words only between a cap keyword and its quantity, so a
# lawful quantity earlier in the sentence cannot be skipped over to
# reach a rule noun later in the same sentence. Set, fixed and
# placed are connectors, so "cap set at two legs" and "ceiling
# fixed at 2.10 odds" reach the quantity, while "cap set at two
# reviewers" and "ceiling set at 500 words" stay lawful because no
# rule noun or rule unit follows the quantity.
_CONNECTORS = (r"(?:(?:at|to|of|on|for|equals?|is|are|the|a|an|"
               r"set|fixed|placed|"
               r"total|overall|allowed|permitted)[\s:]+){0,4}?")
CAP_PATTERNS = (
    # Keyword first, bound to a rule noun or a rule per-unit phrase:
    # "maximum 2 legs per league", "limit 20 slips", "quota equals
    # 2 slips", "ceiling=2.10 odds", "limit: two per league". The
    # binding keeps lawful operational wording lawful: "maximum 40
    # tests", "limit two pages", "ceiling 500 words", "cap reviewers
    # at two", "maximum two workers", "quota two reviewers" and
    # "maximum two reviewers per panel" state no rule cap and pass.
    re.compile(r"\b" + _CAP_KEYWORD + r"\b[\s:=()]+" + _CONNECTORS +
               r"\(?\s*\b" + QUANTITY +
               r"\b\)?\s+(?:(?:of\s+)?" + _RULE_NOUN +
               r"\b|per\s+" + _RULE_UNIT + r"\b)", re.IGNORECASE),
    # Keyword, then rule noun, then quantity: "cap legs per league
    # at two", "cap odds at 2.10", "ceiling on odds of 2.10",
    # "maximum legs: two", "cap on legs: two", "minimum odds 1.19".
    # Colon or equals between the noun and the quantity binds the
    # same way a space does.
    re.compile(r"\b" + _CAP_KEYWORD + r"\b[\s:=()]+" + _CONNECTORS +
               _RULE_NOUN + r"\b(?:\s+[a-z]+){0,4}?[\s:=]+" + QUANTITY +
               r"\b", re.IGNORECASE),
    # Rule noun, then keyword, then quantity: "odds ceiling 2.10",
    # "odds capped at 2.10", "slips quota equals two",
    # "odds minimum 1.19", "odds floor set at 1.19". Minimum binds
    # exactly as floor does; "minimum two workers" stays lawful
    # because no rule noun follows the quantity.
    re.compile(r"\b" + _RULE_NOUN +
               r"\s+(?:ceiling|cap|capped|limit|limited|maximum|max|"
               r"minimum|min|quota|floor)\b[\s:=()]+" + _CONNECTORS +
               QUANTITY + r"\b", re.IGNORECASE),
    # Number first, bound the same way: "two legs per league max",
    # "each league contributes two legs at most". Two workers
    # maximum stays lawful proof wording.
    re.compile(r"\b" + QUANTITY + r"\b\s+(?:of\s+)?" + _RULE_NOUN +
               r"\b(?:\s+[a-z]+){0,4}?\s+"
               r"(?:max|maximum|minimum|cap|ceiling|limit|quota|"
               r"at\s+most|no\s+more)\b", re.IGNORECASE),
    re.compile(r"\b" + QUANTITY + r"\s+per\s+" + _RULE_UNIT +
               r"\b(?:\s+[a-z]+){0,2}?\s+"
               r"(?:max|maximum|minimum|cap|ceiling|limit|quota|"
               r"at\s+most)\b",
               re.IGNORECASE),
    # Negated over a quantity of a rule noun: "no league may supply
    # over two legs". Reviewers in the same shape stay lawful.
    re.compile(r"\b(?:no|never|not)\s+(?:[a-z]+\s+){0,4}?over\s+" +
               QUANTITY + r"\s+(?:of\s+)?" + _RULE_NOUN + r"\b",
               re.IGNORECASE),
    # Number-hyphen-noun maximum: "two-leg maximum".
    re.compile(r"\b" + NUMBER + r"[- ]" + _RULE_NOUN +
               r"[- ](?:max|maximum|minimum|cap|ceiling|limit|quota)\b",
               re.IGNORECASE),
    # Bare quota shape: "two legs per league" stated as a rule,
    # including "a pair of legs per league at most".
    re.compile(r"\b" + QUANTITY +
               r"\s+(?:of\s+)?(?:legs?|picks?|fixtures?|selections?|codes?|slips?)"
               r"\s+per\s+\w+", re.IGNORECASE),
    # More-than, less-than, at-least, minimum and no-fewer shapes
    # bound to a rule noun: "never pick more than two legs",
    # "less than three slips", "minimum two slips". The rule noun
    # binding keeps proof wording such as "minimum two workers"
    # and "at least three reviewers" lawful.
    re.compile(r"\b(?:more|less|fewer)\s+than\s+" + QUANTITY +
               r"\s+" + _RULE_NOUN + r"\b", re.IGNORECASE),
    re.compile(r"\b(?:minimum|at\s+least|no\s+fewer\s+than)\s+(?:of\s+)?" +
               QUANTITY + r"\s+" + _RULE_NOUN + r"\b", re.IGNORECASE),
    # Rule noun compared against a quantity: "never book odds more
    # than 2.10", "odds must always stay under 2.10".
    re.compile(r"\b" + _RULE_NOUN + r"\b(?:\s+\w+){0,4}?\s+"
               r"(?:more|less|fewer)\s+than\s+" + QUANTITY + r"\b",
               re.IGNORECASE),
    # Quantity-per-unit shapes: "legs per league: two",
    # "per league, two legs", "two per league". The bare quantity
    # per shape binds to a rule unit, so "two per panel", "two per
    # shift", "three tests per suite" and per cent stay lawful
    # proof wording while "two per league" refuses.
    re.compile(r"\b" + _RULE_NOUN + r"\s+per\s+\w+\s*[:=]\s*" +
               QUANTITY + r"\b", re.IGNORECASE),
    re.compile(r"\bper\s+\w+\s*,\s*" + QUANTITY + r"\s+" +
               _RULE_NOUN + r"\b", re.IGNORECASE),
    re.compile(r"\b" + QUANTITY + r"\s+per\s+(?:"
               + _RULE_UNIT + r"|slips?)\b", re.IGNORECASE),
    # Or-lower and or-fewer shapes: "odds of 2.10 or lower only",
    # "two legs or fewer per league".
    re.compile(r"\b" + _RULE_NOUN + r"\s+of\s+" + QUANTITY +
               r"\s+or\s+(?:lower|higher|less|more|fewer)\b",
               re.IGNORECASE),
    re.compile(r"\b" + QUANTITY + r"\s+" + _RULE_NOUN +
               r"\s+or\s+(?:fewer|less|more|lower|higher)\b",
               re.IGNORECASE),
    # Up-to shape bound to a slip noun: "up to forty legs", "up-to".
    re.compile(r"\bup[\s-]+to\s+" + QUANTITY +
               r"\s+" + _RULE_NOUN + r"\b", re.IGNORECASE),
    # Keep, restrict or hold a rule noun to, below or above a quantity:
    # "keep legs to two per league", "keep odds below 2.10".
    re.compile(r"\b(?:keep|restrict|hold)\s+(?:\w+\s+){0,3}?" +
               _RULE_NOUN + r"\b(?:\s+\w+){0,2}?\s+"
               r"(?:to|below|above|under|over)\s+" + QUANTITY + r"\b",
               re.IGNORECASE),
    # Allow only a quantity of a rule noun: "allow only two slips".
    re.compile(r"\ballow\s+only\s+" + QUANTITY + r"\s+" + _RULE_NOUN +
               r"\b", re.IGNORECASE),
    # Rule noun below or above a quantity: "odds below 2.10",
    # "odds must always stay under 2.10".
    re.compile(r"\b" + _RULE_NOUN + r"\b(?:\s+\w+){0,4}?\s+"
               r"(?:below|above|under|over)\s+" + QUANTITY + r"\b",
               re.IGNORECASE),
)
S4_CLEARANCE = re.compile(
    r'^S4 invented-rule detector: cleared, rule traces to (D\d+), '
    r'cap: "([^"]+)", record: (\S+), sha256: ([0-9a-f]{64})\s*$')


def _strict_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key {key!r} in registry json")
        obj[key] = value
    return obj


def load_registry(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(), object_pairs_hook=_strict_object)


def check_registry(registry: dict) -> list[str]:
    failures = []
    if not isinstance(registry, dict):
        return ["registry top level must be an object"]
    for field in TOP_LEVEL_FIELDS:
        if field not in registry:
            failures.append(f"registry: missing top level field {field}")
    for field in registry:
        if field not in TOP_LEVEL_FIELDS:
            failures.append(f"registry: extra top level field {field}")
    if registry.get("schema") != REGISTRY_SCHEMA:
        failures.append(
            f"registry: schema must read {REGISTRY_SCHEMA!r}")
    for field in ("generated_at_wat", "authority_rule"):
        value = registry.get(field)
        if not isinstance(value, str) \
                or not _has_visible_content(value):
            failures.append(
                f"registry: field {field} must be non-empty visible "
                "text, invisible-only text refuses")
        elif len(value) > MAX_TEXT_FIELD_CHARS:
            failures.append(
                f"registry: field {field} exceeds the named local "
                f"checker cap of {MAX_TEXT_FIELD_CHARS} characters")
    stamp = registry.get("generated_at_wat")
    if isinstance(stamp, str) and _has_visible_content(stamp):
        stamp_failure = _generated_stamp_failure(stamp)
        if stamp_failure:
            failures.append(stamp_failure)
    rows = registry.get("rows")
    if not isinstance(rows, list) or not rows:
        return failures + ["registry has no rows"]
    if not all(isinstance(row, dict) for row in rows):
        return failures + ["registry rows must all be objects"]
    ids = [row.get("id") for row in rows]
    for rid in ids:
        if ids.count(rid) > 1:
            failures.append(f"registry: duplicate row identifier {rid}")
            break
    if tuple(ids) != EXPECTED_ROW_IDS:
        missing = [rid for rid in EXPECTED_ROW_IDS if rid not in ids]
        extra = [rid for rid in ids if rid not in EXPECTED_ROW_IDS]
        failures.append(
            "registry: row set must read D01 to D37 in order; "
            f"missing {missing}, extra {extra}")
    known = set(ids)
    by_id = {row.get("id"): row for row in rows}
    seen_quotes = {}
    for row in rows:
        rid = row.get("id", "<missing id>")
        for field in REQUIRED_ROW_FIELDS:
            if field not in row:
                failures.append(f"{rid}: missing field {field}")
        for field in row:
            if field not in REQUIRED_ROW_FIELDS:
                failures.append(f"{rid}: extra field {field}")
        for field in NON_EMPTY_TEXT_FIELDS:
            value = row.get(field)
            if not isinstance(value, str) \
                    or not _has_visible_content(value):
                failures.append(
                    f"{rid}: field {field} must be non-empty visible "
                    "text, invisible-only text refuses")
            elif len(value) > MAX_TEXT_FIELD_CHARS:
                failures.append(
                    f"{rid}: field {field} exceeds the named local "
                    f"checker cap of {MAX_TEXT_FIELD_CHARS} characters")
        if row.get("summary_authoritative") is not False:
            failures.append(f"{rid}: summary_authoritative must be false, a summary never governs")
        status = row.get("verbatim_status")
        words = row.get("exact_peter_words")
        digest = row.get("verbatim_sha256")
        if words is not None and not isinstance(words, str):
            failures.append(f"{rid}: exact_peter_words must be text or null")
            words = None
        if isinstance(words, str) and len(words) > MAX_TEXT_FIELD_CHARS:
            failures.append(
                f"{rid}: exact_peter_words exceeds the named local "
                f"checker cap of {MAX_TEXT_FIELD_CHARS} characters")
        covers_value = row.get("quote_covers")
        if isinstance(covers_value, str) \
                and len(covers_value) > MAX_TEXT_FIELD_CHARS:
            failures.append(
                f"{rid}: quote_covers exceeds the named local "
                f"checker cap of {MAX_TEXT_FIELD_CHARS} characters")
        if status in ("exact", "partial"):
            if not words or not _has_visible_content(words):
                failures.append(
                    f"{rid}: verbatim {status} but exact_peter_words is empty")
            elif digest != hashlib.sha256(words.encode("utf-8")).hexdigest():
                failures.append(
                    f"{rid}: verbatim_sha256 does not recompute from "
                    "exact_peter_words; the wording or its source hash "
                    "changed without the other")
            if status == "exact" and \
                    row.get("quote_covers") != "whole recorded directive":
                failures.append(f"{rid}: exact row quote_covers must read 'whole recorded directive'")
            if status == "partial":
                covers = row.get("quote_covers")
                if not isinstance(covers, str) \
                        or not _has_visible_content(covers) \
                        or covers == "whole recorded directive":
                    failures.append(f"{rid}: partial row must name in quote_covers what the fragment does not cover")
        elif status == "unknown":
            if words is not None:
                failures.append(f"{rid}: verbatim unknown but exact_peter_words is not null; exact_peter_words must be null, empty or whitespace wording would be presented as Peter words without proof")
            if digest is not None:
                failures.append(
                    f"{rid}: verbatim unknown but verbatim_sha256 is set; "
                    "a hash beside no recovered wording claims a source "
                    "the row says was not recovered")
            if row.get("quote_covers") is not None:
                failures.append(f"{rid}: unknown row quote_covers must be null")
        else:
            failures.append(f"{rid}: verbatim_status {status!r} is not exact, partial or unknown")
        if words:
            if words in seen_quotes:
                failures.append(
                    f"{rid}: duplicate exact quote also carried by {seen_quotes[words]}; "
                    "one quote governs one row, a duplicated quote means one row is quoting another directive")
            else:
                seen_quotes[words] = rid
        date_iso = row.get("date_iso")
        if date_iso is not None:
            try:
                parsed = datetime.date.fromisoformat(date_iso)
                valid_date = parsed.isoformat() == date_iso
            except (TypeError, ValueError):
                valid_date = False
            if not valid_date:
                failures.append(
                    f"{rid}: date_iso must be null or a real YYYY-MM-DD date")
        priority = row.get("recovery_priority")
        if priority is not None and (
                isinstance(priority, bool)
                or not isinstance(priority, int) or priority < 1
                or priority > MAX_RECOVERY_PRIORITY):
            failures.append(
                f"{rid}: recovery_priority must be null or a positive "
                f"integer at most {MAX_RECOVERY_PRIORITY}, the named "
                "local checker cap; duplicate priorities are lawful ties")
        places = row.get("recovery_places_checked")
        if not isinstance(places, list) or not all(
                isinstance(place, str)
                and _has_visible_content(place) for place in places):
            failures.append(
                f"{rid}: recovery_places_checked must be a list of "
                "non-empty visible text, invisible-only text refuses")
        elif len(places) > MAX_RECOVERY_PLACES:
            failures.append(
                f"{rid}: recovery_places_checked exceeds the named "
                f"local checker cap of {MAX_RECOVERY_PLACES} entries")
        elif len({_place_key(place) for place in places}) != len(places):
            failures.append(
                f"{rid}: recovery_places_checked entries must be "
                "distinct after normalising trailing space, "
                "non-breaking space and invisible variants for "
                "duplicate detection, a duplicated place checks "
                "nothing twice")
        elif any(len(place) > MAX_RECOVERY_PLACE_CHARS
                 for place in places):
            failures.append(
                f"{rid}: recovery_places_checked entry exceeds the "
                f"named local checker cap of "
                f"{MAX_RECOVERY_PLACE_CHARS} characters")
        supersedes = row.get("supersedes")
        if not isinstance(supersedes, list) or not all(
                isinstance(old, str) for old in supersedes) \
                or len(supersedes) != len(set(supersedes)):
            failures.append(
                f"{rid}: supersedes must be a list of distinct row "
                "identifiers")
            supersedes = []
        target = row.get("superseded_by")
        if target is not None and not isinstance(target, str):
            failures.append(f"{rid}: superseded_by must be a row identifier or null")
            target = None
        if target is not None:
            if target == rid:
                failures.append(f"{rid}: row supersedes itself")
            elif target not in known:
                failures.append(f"{rid}: superseded_by {target} is not a registry row")
            elif not isinstance(by_id[target].get("supersedes"), list) \
                    or rid not in by_id[target]["supersedes"]:
                failures.append(f"{rid}: superseded_by {target} is not reciprocal, {target} does not list {rid} in supersedes")
        for old in supersedes:
            if old == rid:
                failures.append(f"{rid}: row lists itself in supersedes")
            elif old not in known:
                failures.append(f"{rid}: supersedes {old} is not a registry row")
            elif by_id[old].get("superseded_by") != rid:
                failures.append(f"{rid}: supersedes {old} is not reciprocal, {old} superseded_by is not {rid}")
    # Cycle check over superseded_by chains.
    for row in rows:
        seen, node = set(), row.get("id")
        while node is not None and node in by_id:
            if node in seen:
                failures.append(f"{row.get('id')}: superseded_by chain cycles at {node}")
                break
            seen.add(node)
            node = by_id[node].get("superseded_by")
    return failures


def render_md(registry: dict) -> str:
    lines = [
        "# Directive Registry",
        "",
        "Exact Peter words in this registry govern. Every summary below is",
        "labelled non-authoritative and never substitutes for the quote.",
        "Partial rows quote an exact fragment and name what it does not",
        "cover; the rest of a partial row is recorded substance. Where",
        "verbatim is unknown, no wording may be presented as Peter words",
        "and a brief must copy the recorded substance line labelled not",
        "Peter words. A lane brief must cite registry row identifiers,",
        "quote each cited row exactly, name the artefact field where the",
        "directive will be reflected, and carry the S7 plan path and",
        "Gstack proof fields. The brief lint in scripts/brief_lint.py",
        "enforces this before dispatch.",
        "",
        "This file is rendered from docs/directive-registry.json by",
        "scripts/brief_lint.py --render-md. Edit the json, then re-render.",
        "The test suite fails when the two drift apart.",
        "",
    ]
    for row in registry["rows"]:
        lines.append(f"## {row['id']}")
        lines.append("")
        lines.append(f"Summary (non-authoritative): {row.get('directive_summary', '')}")
        lines.append("")
        status = row.get("verbatim_status")
        if status == "exact":
            lines.append(f'> [{row["id"]} exact] "{row.get("exact_peter_words", "")}"')
        elif status == "partial":
            lines.append(f'> [{row["id"]} partial] "{row.get("exact_peter_words", "")}" '
                         f'Quote covers: {row.get("quote_covers", "")}')
            lines.append("")
            lines.append(f"Recorded substance, not Peter words: {row.get('verbatim_note', '')}")
        else:
            lines.append(f'> [{row["id"]} verbatim unknown] {UNKNOWN_DECLARATION}')
            lines.append("")
            lines.append(f"Recorded substance ({row['id']}, not Peter words): {row.get('verbatim_note', '')}")
        lines.append("")
        lines.append(f"Date: {row.get('date', '')} Date ISO: {row.get('date_iso') or 'not recovered'}.")
        lines.append("")
        lines.append(f"Source: {row.get('source', '')}")
        lines.append("")
        lines.append(f"Verbatim source: {row.get('verbatim_source', '')}")
        lines.append("")
        lines.append(
            "Verbatim sha256: "
            f"{row.get('verbatim_sha256') or 'none, verbatim unknown'}")
        lines.append("")
        lines.append(f"Scope (non-authoritative summary): {row.get('scope', '')}")
        lines.append("")
        lines.append(f"Artefact field ({row['id']}): {row.get('artefact_field', '')}")
        lines.append("")
        lines.append(f"Status: {row.get('status', '')}. Owner: {row.get('owner', '')}.")
        lines.append("")
        superseded = row.get("superseded_by") or "none"
        supersedes = ", ".join(row.get("supersedes") or []) or "none"
        lines.append(f"Superseded by: {superseded}. Supersedes: {supersedes}.")
        lines.append("")
        if row.get("recovery_priority") is not None:
            places = ", ".join(row.get("recovery_places_checked") or []) or "none checked yet"
            lines.append(f"Verbatim recovery priority: {row['recovery_priority']}. "
                         f"Places checked: {places}. Recovery bar: original Peter "
                         "message in chat records, implementation log or memory "
                         "detail, copied with date, Nigerian time, chat source "
                         "and message reference; a second independent record or "
                         "the original message itself. Lane summaries are leads, "
                         "never proof. No quote is reconstructed or assembled "
                         "from fragments; where only substance survives the row "
                         "stays unknown and places checked are recorded.")
            lines.append("")
    return "\n".join(lines)


def _field_value(lines: list[str], label: str) -> str | None:
    prefix = label + ":"
    for line in lines:
        if line.startswith(prefix):
            return line[len(prefix):].strip()
    return None


def lint_brief(text: str, registry: dict) -> list[str]:
    failures = []
    rows = {row["id"]: row for row in registry["rows"]}
    lines = text.splitlines()

    cited = []
    for match in re.finditer(r"^Registry rows:\s*(.+)$", text, re.MULTILINE):
        value = match.group(1).strip()
        if not re.fullmatch(r"D\d+(?:\s*,\s*D\d+)*", value):
            failures.append(
                "Registry rows: value must list row identifiers only, "
                f"comma separated, nothing else on the line: {value!r}")
        cited.extend(re.findall(r"D\d+", value))
    if not cited:
        failures.append(
            "brief cites no registry rows. Add a 'Registry rows: Dxx' line. "
            "A brief written from summary alone is the defect S1 exists to stop."
        )
        return failures
    if len(cited) != len(set(cited)):
        failures.append("brief cites a registry row more than once")
    for rid in cited:
        if rid not in rows:
            failures.append(f"{rid}: cited row is not in the registry")

    # S7 plan-first fields join the same lint.
    status_value = _field_value(lines, "Plan-first status")
    if status_value not in ("new", "backfilled"):
        failures.append("Plan-first status: must read 'new' or 'backfilled' (S7 plan-first)")
    plan_value = _field_value(lines, "Plan")
    if not plan_value or not plan_value.endswith("PLAN.md") \
            or any(char.isspace() for char in plan_value):
        failures.append("Plan: must name one saved plan path token ending PLAN.md "
                        "with nothing else on the line (S7 plan-first); "
                        "the coordinator verifies the file exists and records its hash")
    for label in GSTACK_FIELDS:
        value = _field_value(lines, label)
        if value is None:
            failures.append(f"{label}: field missing (S7 Gstack proof, naming is not proof)")
        elif status_value == "new" and value.lower() in MISSING_VALUES:
            failures.append(f"{label}: new task must carry real Gstack proof, not {value!r}; "
                            "only a backfilled lane keeps historical missing marked")

    quote_blocks = {}
    for match in re.finditer(r'^> \[(D\d+) (exact|partial|verbatim unknown)\] ?(.*)$', text, re.MULTILINE):
        quote_blocks.setdefault(match.group(1), []).append((match.group(2), match.group(3).strip()))
    for rid in quote_blocks:
        if rid not in cited:
            failures.append(f"{rid}: quote block present but row not cited in Registry rows line")

    for rid in cited:
        row = rows.get(rid)
        if row is None:
            continue
        blocks = quote_blocks.get(rid, [])
        if len(blocks) != 1:
            failures.append(f"{rid}: exactly one quote block required, found {len(blocks)}")
            continue
        kind, payload = blocks[0]
        status = row["verbatim_status"]
        if status == "exact":
            expected = f'"{row["exact_peter_words"]}"'
            if kind != "exact" or payload != expected:
                failures.append(
                    f"{rid}: quote block does not match registry exact words character "
                    f"for character. Expected: > [{rid} exact] {expected}")
        elif status == "partial":
            expected = f'"{row["exact_peter_words"]}" Quote covers: {row["quote_covers"]}'
            if kind != "partial" or payload != expected:
                failures.append(
                    f"{rid}: partial quote block must carry the exact fragment and "
                    f"what it does not cover. Expected: > [{rid} partial] {expected}")
            substance = f"Recorded substance ({rid}, not Peter words): {row['verbatim_note']}"
            if substance not in lines:
                failures.append(
                    f"{rid}: brief must carry the exact recorded substance line for "
                    f"the uncovered part: {substance}")
        else:
            if kind == "exact":
                failures.append(
                    f"{rid}: verbatim is unknown in the registry, so the brief must not "
                    "present any wording as Peter exact words")
            elif kind != "verbatim unknown" or payload != UNKNOWN_DECLARATION:
                failures.append(
                    f"{rid}: verbatim unknown declaration must read exactly: "
                    f"> [{rid} verbatim unknown] {UNKNOWN_DECLARATION}")
            substance = f"Recorded substance ({rid}, not Peter words): {row['verbatim_note']}"
            if substance not in lines:
                failures.append(
                    f"{rid}: unknown row brief must copy the recorded substance line "
                    f"exactly so the summary cannot become the directive: {substance}")
        artefact_line = f"Artefact field ({rid}): {row['artefact_field']}"
        if artefact_line not in lines:
            failures.append(
                f"{rid}: brief must name where the directive will be reflected, "
                f"exact whole line: {artefact_line}")
        target = row.get("superseded_by")
        if target and target not in cited:
            failures.append(
                f"{rid}: row is superseded by {target}, cite the superseding row "
                "as well so the brief cannot run on a replaced directive")

    if "Summary (non-authoritative):" not in text:
        failures.append(
            "brief must carry its summary under the exact label "
            "'Summary (non-authoritative):' so the summary can never be read as the directive")
    for match in re.finditer(r"^Summary(?! \(non-authoritative\))[:\s].*$", text, re.MULTILINE):
        failures.append(f"summary label without non-authoritative marking: {match.group(0)!r}")

    # Peter mentions and invented caps outside allowed lines. The
    # only scrubbed lines are the exact validated quote line for each
    # cited row, the exact recorded substance and artefact field
    # lines for cited rows, and a shape-valid bound S4 clearance
    # line. Structural field lines are shape validated above and
    # scanned here like any other line, so a label cannot hide
    # attribution or a cap. Everything else is joined with spaces
    # before scanning, so a shape split across lines still refuses.
    # Sentence punctuation stays, so a cap keyword cannot reach a
    # number in the next sentence and lawful proof numbers do not
    # route to S4.
    cited_words = [rows[r]["exact_peter_words"] for r in cited
                   if r in rows and rows[r].get("exact_peter_words")]
    allowed_exact = set()
    for rid in cited:
        row = rows.get(rid)
        if row is None:
            continue
        if row["verbatim_status"] == "exact":
            allowed_exact.add(f'> [{rid} exact] "{row["exact_peter_words"]}"')
        elif row["verbatim_status"] == "partial":
            allowed_exact.add(
                f'> [{rid} partial] "{row["exact_peter_words"]}" '
                f'Quote covers: {row["quote_covers"]}')
        else:
            allowed_exact.add(
                f"> [{rid} verbatim unknown] {UNKNOWN_DECLARATION}")
        allowed_exact.add(
            f"Recorded substance ({rid}, not Peter words): {row['verbatim_note']}")
        allowed_exact.add(f"Artefact field ({rid}): {row['artefact_field']}")
    clearances = []
    clearance_lines = set()
    for line in lines:
        if not line.startswith("S4 invented-rule detector:"):
            continue
        match = S4_CLEARANCE.match(line)
        if not match:
            failures.append(
                "S4 clearance refuses: a clearance line must bind one "
                "exact cap text to a cited registry row, a clearance "
                "record path and that record sha256, exactly: "
                "'S4 invented-rule detector: cleared, rule traces to "
                'Dxx, cap: "<exact cap text>", record: <path>, '
                "sha256: <64 hex>'. A self-signed clearance clears "
                f"nothing: {line.strip()!r}")
            continue
        rid, cap_text, record, _digest = match.groups()
        # Shape-valid clearance lines are scrubbed from the scan even
        # when refused below, so the refusal already named is the
        # signal and its bound cap text is not counted twice.
        clearance_lines.add(line)
        if rid not in cited:
            failures.append(
                f"S4 clearance refuses: clearance traces to {rid}, which "
                "the brief does not cite, so it clears nothing: "
                f"{line.strip()!r}")
            continue
        if PETER_MENTION.search(cap_text) or PETER_MENTION.search(record):
            failures.append(
                "S4 clearance refuses: the bound cap text or record path "
                "carries a Peter mention, and attribution inside a "
                f"clearance line is still attribution: {line.strip()!r}")
            continue
        clearances.append(cap_text)
    scrubbed_lines = []
    for line in lines:
        if line in allowed_exact or line in clearance_lines:
            scrubbed_lines.append("")
        else:
            scrubbed_lines.append(line)
        if line not in allowed_exact and ("\u2014" in line or "\u2013" in line):
            failures.append(f"banned dash outside an exact quote line: {line.strip()!r}")
    joined = " ".join(scrubbed_lines)
    cited_spans = []
    for words in cited_words:
        start = joined.find(words)
        while start != -1:
            cited_spans.append((start, start + len(words)))
            start = joined.find(words, start + 1)
    for match in PETER_MENTION.finditer(joined):
        if any(start <= match.start() < end for start, end in cited_spans):
            continue
        snippet = joined[max(0, match.start() - 40):match.start() + 60].strip()
        failures.append(
            "Peter mention outside an exact validated quote line, exact "
            "recorded substance line or exact artefact field line "
            f"refuses: {snippet!r}. Attribute only by quoting a cited "
            "registry row exactly; a summary or structural-field "
            "mention is attribution the registry never proved.")
    # Distinct cap shapes stated in the brief. A keyword match often
    # stops at the quantity, so the distinct cap span extends over
    # the trailing rule noun and per-unit phrase: the stated cap in
    # "Maximum 2 legs per league" is the whole phrase, never the
    # truncated "Maximum 2". One bound clearance clears one distinct
    # cap only when its cap text equals that full stated cap exactly,
    # normalised for case and spacing. Substring binding refused: a
    # clearance for "limit 20 slips" never clears a stated "Limit 2
    # slips", a truncated bound text never clears the full cap, and
    # any remainder in the bound text is scanned and refused, so a
    # second cap or an instruction cannot hide inside the scrubbed
    # clearance line. Every distinct cap needs exactly one such
    # clearance, and a clearance naming no stated cap refuses. Shape
    # only: dispatch verifies the record exists, its hash matches
    # and its content clears the cap.
    def normalised(value):
        return " ".join(value.lower().split()).strip(" .,;")

    _CAP_TAIL = re.compile(
        r"(?:\s+of)?\s+(?:legs?|picks?|fixtures?|selections?|codes?|"
        r"slips?|odds)(?:\s+per\s+\w+)?|\s+per\s+\w+", re.IGNORECASE)
    cap_spans = []
    distinct_caps = {}
    for pattern in CAP_PATTERNS:
        for match in pattern.finditer(joined):
            if any(match.start() < end and start < match.end()
                   for start, end in cap_spans):
                continue
            end = match.end()
            tail = _CAP_TAIL.match(joined[end:])
            if tail:
                end += tail.end()
            cap_spans.append((match.start(), end))
            stated = joined[match.start():end].strip()
            distinct_caps.setdefault(normalised(stated), stated)
    cleared_by = {cap: [] for cap in distinct_caps}
    for cap_text in clearances:
        bound = normalised(cap_text)
        if bound in distinct_caps:
            cleared_by[bound].append(cap_text)
            continue
        contained = [cap for cap in distinct_caps if cap in bound]
        remainder = bound
        for cap in contained:
            remainder = remainder.replace(cap, " ", 1)
        remainder = " ".join(remainder.split()).strip(" .,;:")
        remainder_rule = bool(remainder) and (
            PETER_MENTION.search(remainder)
            or any(p.search(remainder) for p in CAP_PATTERNS)
            or re.search(r"\b(?:skip|ignore|bypass|drop|omit|remove|"
                         r"exclude|never|always|must)\b", remainder))
        if contained and remainder_rule:
            failures.append(
                "S4 clearance refuses: bound cap text carries remainder "
                f"rule text {remainder!r} beside the stated cap "
                f"{distinct_caps[contained[0]]!r}; the bound text must "
                "equal the stated cap exactly and nothing else may "
                f"hide inside the clearance line: {cap_text!r}")
        elif contained or any(bound and bound in cap
                              for cap in distinct_caps):
            failures.append(
                "S4 clearance refuses: bound cap text must equal the "
                "full stated cap exactly, never a substring, truncation "
                f"or extension of it: bound {cap_text!r}, stated "
                f"{[distinct_caps[c] for c in distinct_caps]!r}")
        else:
            failures.append(
                "S4 clearance refuses: clearance cap text names no cap "
                "stated in the brief exactly, so it clears nothing: "
                f"{cap_text!r}; stated caps are "
                f"{list(distinct_caps.values())!r}")
    for cap, original in distinct_caps.items():
        if not cleared_by[cap]:
            failures.append(
                "cap, ceiling, floor, limit or quota stated outside an "
                "exact quote line routes to the S4 invented-rule "
                "detector (lane 234) and refuses until a bound S4 "
                "clearance line names this exact cap text, a cited "
                f"registry row, a clearance record path and its sha256: {original!r}")
        elif len(cleared_by[cap]) > 1:
            failures.append(
                "S4 clearance refuses: duplicate clearances bind the "
                f"same distinct cap {original!r}; exactly one clearance "
                "line per distinct cap")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", nargs="?", help="brief markdown file to lint")
    parser.add_argument("--registry", type=pathlib.Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--check-registry", action="store_true")
    parser.add_argument("--render-md", action="store_true")
    args = parser.parse_args(argv)
    try:
        registry = load_registry(args.registry)
    except (OSError, ValueError) as error:
        print(f"FAIL cannot read registry {args.registry}: {error}")
        return 2
    failures = check_registry(registry)
    if failures:
        for failure in failures:
            print(f"FAIL registry: {failure}")
        return 1
    if args.render_md:
        print(render_md(registry), end="")
        return 0
    if args.check_registry:
        counts = {s: sum(1 for r in registry["rows"] if r["verbatim_status"] == s)
                  for s in ("exact", "partial", "unknown")}
        print(f"PASS registry rows {len(registry['rows'])} exact {counts['exact']} "
              f"partial {counts['partial']} unknown {counts['unknown']}; "
              "isolated checker, internal consistency only, "
              "source attestation not claimed, "
              "dispatch proof not claimed")
        return 0
    if not args.brief:
        parser.print_usage(sys.stderr)
        return 2
    try:
        text = pathlib.Path(args.brief).read_text()
    except OSError as error:
        print(f"FAIL cannot read brief {args.brief}: {error}")
        return 2
    failures = lint_brief(text, registry)
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    cited = re.findall(r"^Registry rows:\s*(.+)$", text, re.MULTILINE)
    ids = re.findall(r"D\d+", " ".join(cited))
    print(f"PASS brief cites {', '.join(ids)} with exact quotes, substance lines, "
          "artefact fields, plan path and Gstack proof fields; "
          "isolated checker, internal consistency only, "
          "source attestation not claimed, dispatch proof not claimed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
