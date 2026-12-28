"""Context rehydration pack and drift checker (solution S5, 25 Dec 2026).

Why this exists, in plain words. When a long conversation is compacted,
the agent wakes up holding a summary. A summary is an interpretation. It
drops boundaries, and the agent then rebuilds the plan from the summary
instead of from the recorded directives. That is how Oracle native slips fell
out of a plan and an invented league cap walked in.

The fix has two halves. build_pack freezes what the agent must reread:
the directive registry rows, the compliance matrix with its row status,
the done-so-far artefacts with their hashes, the git heads, and the
generation state. The summary rides along, labelled non-authoritative.
check_plan then diffs the agent's continuation plan against that pack
before work resumes. A summary-only basis fails. A violated or unproven
row that the plan neither cites nor defers to a named owner with a
reason fails by row name. A rule with no registry row behind it is an
orphan rule and fails. An artefact the plan claims to have checked must
match the pack hash, so stale bytes cannot pass as current truth.

This module checks presence, tracing and freshness. It never judges
whether a cited row is truly satisfied. That judgement stays with the
compliance matrix gate and the artefact itself.

Hostile shapes refuse by name, never crash: one bounded plain shape
guard runs before hashing and scanning, refusing integers beyond the
named magnitude bound and lone surrogate strings, finding messages
echo hostile text only through one bounded clean echo helper, input
sizes and counts are capped by name with file bytes counted while
reading a regular file, and a missing or mismatched recorded pack
hash stops the check before any pack named file is hashed.
"""
import argparse
import hashlib
import math
import json
import os
import re
import stat
import sys
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

LAGOS = ZoneInfo("Africa/Lagos")
SCHEMA = "context-rehydration-pack-v2"
SUMMARY_LABEL = (
    "Interpretation only. This summary is not authoritative. "
    "Registry rows and artefact hashes in this pack rule."
)
# Words that mark a restriction. A restriction with no registry row is
# the invented-rule class: caps, filters, demotions, watchlists, gates.
RESTRICTION_WORDS = re.compile(
    r"\b(caps?|capped|capping|limits?|limited|limiting|"
    r"filters?|filtered|filtering|excludes?|excluded|excluding|"
    r"exclusions?|demot\w*|watchlists?|fences?|fenced|"
    r"blocks?|blocked|blocking|bans?|banned|thresholds?|"
    r"ceilings?|floors?|maximum|max|never|only|"
    r"drops?|dropped|dropping|skips?|skipped|quotas?|"
    r"restrict\w*|trims?|trimmed|shrinks?|shrunk|omits?|omitted|"
    r"removes?|removed|discard\w*|reject\w*|ineligible|cutoffs?|"
    r"blacklist\w*|disallow\w*|vetoes?|vetoed)\b"
    r"|\b(at most|no more than|at least|upper bound|lower bound)\b",
    re.IGNORECASE,
)
# The same listed restriction words as finite forms, plus the
# prefix families the pattern above spells with a word tail, so a
# joined shape whose digit positions each match either reading of
# that digit can judge per position against the list. This tuple
# and RESTRICTION_WORDS name one list in two shapes and change
# together, never one without the other.
RESTRICTION_WORD_FORMS = (
    "cap", "caps", "capped", "capping", "limit", "limits",
    "limited", "limiting", "filter", "filters", "filtered",
    "filtering", "exclude", "excludes", "excluded", "excluding",
    "exclusion", "exclusions", "watchlist", "watchlists",
    "fence", "fences", "fenced", "block", "blocks", "blocked",
    "blocking", "ban", "bans", "banned", "threshold",
    "thresholds", "ceiling", "ceilings", "floor", "floors",
    "maximum", "max", "never", "only", "drop", "drops",
    "dropped", "dropping", "skip", "skips", "skipped", "quota",
    "quotas", "trim", "trims", "trimmed", "shrink", "shrinks",
    "shrunk", "omit", "omits", "omitted", "remove", "removes",
    "removed", "ineligible", "cutoff", "cutoffs", "veto",
    "vetoes", "vetoed", "atmost", "nomorethan", "atleast",
    "upperbound", "lowerbound",
)
RESTRICTION_WORD_PREFIXES = (
    "demot", "restrict", "blacklist", "discard", "reject",
    "disallow",
)
# A deferral reason must name what it waits on. "Later" is a dropped
# directive wearing a reason costume.
# Shape only: the reason must name a dependency or proof in a phrase,
# not one waiting word. This never proves the dependency is real; the
# recorded owner and review point carry that accountability.
DEFERRAL_REASON_WORDS = re.compile(
    r"\b(blocked on|waiting on|depends on|dependency|gate|"
    r"landing|landed|review|decision|ruling|proof|merge)\b",
    re.IGNORECASE,
)
UNKNOWN_VERBATIM = "unknown verbatim"
DEFAULT_MAX_PACK_AGE_HOURS = 24
# Resource bounds, named so a refusal can cite the bound it hit.
# A pack, plan, matrix or registry beyond these shapes is hostile
# or broken, never a bigger truth to process slowly.
MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_ARTEFACT_BYTES = 64 * 1024 * 1024
MAX_ROWS = 10000
MAX_ITEMS = 10000
MAX_ARTEFACTS = 1000
MAX_STRING = 100000
MAX_DEPTH = 64
MAX_NODES = 200000
# Integer magnitude bound. An integer beyond this refuses by name
# in the shape guard, before hashing, echoing or float conversion
# can raise on its digit count. Honest counts, sizes and stamps
# sit far inside it.
MAX_INTEGER = 2 ** 63 - 1
ECHO_CAP = 160
MESSAGE_CAP = 600
# Cyrillic and Greek letters that read as Latin letters. Folding
# them before the owner and restriction scans stops a lookalike
# spelling hiding a placeholder or a restriction word. The fold
# judges shape only; recorded identity still matches exactly.
HOMOGLYPHS = str.maketrans({
    "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p",
    "\u0441": "c", "\u0445": "x", "\u0443": "y", "\u0456": "i",
    "\u0458": "j", "\u04bb": "h", "\u043a": "k", "\u043c": "m",
    "\u043d": "h", "\u0442": "t", "\u0432": "b", "\u0454": "e",
    "\u03b1": "a", "\u03b5": "e", "\u03bf": "o", "\u03c1": "p",
    "\u03c4": "t", "\u03c7": "x", "\u03ba": "k", "\u03bd": "v",
    "\u03b9": "i", "\u03c5": "u",
})


# The full default ignorable class, by code point range, plus the
# braille blank. Category alone misses shapes such as Hangul
# filler and braille blank, which split a listed word while a
# reader still sees the word whole.
DEFAULT_IGNORABLE_RANGES = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C),
    (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
    (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F),
    (0x2800, 0x2800), (0x3164, 0x3164), (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF),
)


def _is_default_ignorable(ch):
    code = ord(ch)
    return any(low <= code <= high
               for low, high in DEFAULT_IGNORABLE_RANGES)


def _fold_text(text):
    """Unicode fold for shape scans: fullwidth forms become plain,
    the full default ignorable class and format characters drop
    out, combining marks drop out, and homoglyph letters read as
    Latin. Honest names keep their letters; only the scan copy
    changes."""
    folded = unicodedata.normalize("NFKC", str(text))
    folded = "".join(
        ch for ch in folded
        if unicodedata.category(ch) not in ("Cf", "Mn", "Me")
        and not _is_default_ignorable(ch))
    return folded.translate(HOMOGLYPHS)


def _echo(value, cap=ECHO_CAP):
    """One bounded clean echo for every finding message. Hostile
    text is cleaned of control, format, bidi, separator and
    surrogate characters and capped in length, so a finding can
    never flood a log or spoof report text. Short honest values
    stay readable and named rows stay named."""
    if isinstance(value, str):
        text = value
    elif isinstance(value, BaseException):
        # The message names the refusal; cleaning and the cap
        # below bound it like any other hostile text.
        try:
            text = str(value)
        except Exception:
            text = "<%s value>" % type(value).__name__
    elif isinstance(value, bool) or value is None \
            or isinstance(value, float):
        text = repr(value)
    elif isinstance(value, int):
        # Repr of a huge integer raises on its digit count, inside
        # the finding path itself. Name the bound instead.
        text = str(value) if abs(value) <= MAX_INTEGER else \
            "integer beyond the named magnitude bound"
    else:
        # A container repr can be huge or raise on a hostile
        # member. The finding names the shape, never its contents.
        text = "<%s value>" % type(value).__name__
    cleaned = "".join(
        ch if unicodedata.category(ch) not in
        ("Cc", "Cf", "Cs", "Zl", "Zp") else " "
        for ch in text)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > cap:
        marker = "...[truncated]"
        cleaned = cleaned[:cap - len(marker)] + marker
    return cleaned


def _plain_shape_ok(value, depth=0, budget=None):
    """True only for bounded plain JSON shapes: string keys,
    finite numbers within the named integer magnitude bound,
    capped depth, node count and string length.
    Circular, set, bytes, generator and mixed key shapes refuse
    here, by name at the caller, instead of raising in hashing
    or scanning."""
    if budget is None:
        budget = [MAX_NODES]
    budget[0] -= 1
    if budget[0] < 0 or depth > MAX_DEPTH:
        return False
    if value is None or isinstance(value, bool):
        return True
    if isinstance(value, str):
        # A lone surrogate cannot encode as UTF-8, so hashing it
        # raises instead of refusing by name. Refuse it here.
        return len(value) <= MAX_STRING and not any(
            0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    if isinstance(value, int):
        return abs(value) <= MAX_INTEGER
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and _plain_shape_ok(key, depth + 1,
                                                     budget)
            and _plain_shape_ok(item, depth + 1, budget)
            for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return all(_plain_shape_ok(item, depth + 1, budget)
                   for item in value)
    return False


def _coerce_now(now):
    """A usable aware now. A naive value reads as Nigerian time,
    the zone every pack stamp carries; a non-datetime falls back
    to the current Nigerian time here, and the public paths pass
    the raw value to _check_pack first so it names the junk check
    time as malformed_input instead of silently accepting it."""
    if not isinstance(now, datetime):
        return datetime.now(LAGOS)
    if now.tzinfo is None:
        return now.replace(tzinfo=LAGOS)
    return now


def _valid_max_age(value):
    """A finite non-negative hour limit, or None for junk shapes
    such as text, infinity, not-a-number, negative, boolean or
    beyond ten years, which would overflow the time arithmetic."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, int):
        # Range check before any float conversion: math.isfinite
        # on a huge integer raises OverflowError instead of
        # refusing by name.
        return value if 0 <= value <= 87600 else None
    if not math.isfinite(value) or value < 0 or value > 87600:
        return None
    return value


def _now_wat():
    return datetime.now(LAGOS).isoformat(timespec="seconds")


def _bounded_chunks(path, max_bytes):
    """Chunks of a regular file, counted against a named byte
    bound while reading. A size check first and an unbounded read
    after it is no bound at all: a growing file, a pseudo file
    reporting size zero, or a named pipe bypasses the check,
    reads without limit, or blocks. This helper requires a
    regular file, opens without blocking, reads at most the
    bound plus one byte, and refuses by bound name past it."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(
                "input_bound %s is not a regular file, so its "
                "bytes cannot be counted against the %s byte bound"
                % (_echo(path), max_bytes))
        total = 0
        while True:
            chunk = os.read(
                fd, min(65536, max_bytes + 1 - total))
            if not chunk:
                return
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(
                    "input_bound %s is over the %s byte bound"
                    % (_echo(path), max_bytes))
            yield chunk
    finally:
        os.close(fd)


def _read_bounded(path, max_bytes):
    """Whole regular file bytes within a named bound, counted
    while reading through the one bounded read helper."""
    return b"".join(_bounded_chunks(path, max_bytes))


def _sha256_file(path, max_bytes=MAX_ARTEFACT_BYTES):
    """Hash a file within a named size bound, counting bytes
    while hashing. An oversize or non-regular file refuses by
    bound name instead of turning a check into slow disk work
    over bytes nobody froze."""
    digest = hashlib.sha256()
    for chunk in _bounded_chunks(path, max_bytes):
        digest.update(chunk)
    return digest.hexdigest()


def _load_rows(path):
    """Rows from a bounded plain JSON file. Oversize, deeply
    nested or non-plain files refuse by bound name."""
    raw = _read_bounded(path, MAX_INPUT_BYTES)
    try:
        data = json.loads(raw)
    except UnicodeDecodeError:
        raise ValueError(
            "malformed_row %s is not readable UTF-8 JSON"
            % _echo(path))
    except RecursionError:
        raise ValueError(
            "input_bound %s nests deeper than the %s depth "
            "bound" % (_echo(path), MAX_DEPTH))
    if not _plain_shape_ok(data):
        raise ValueError(
            "malformed_row %s is not a bounded plain shape"
            % _echo(path))
    if not isinstance(data, dict):
        # A list shaped matrix or registry file refuses by name
        # here. Accepting it crashed build_pack on the metadata
        # read instead of refusing.
        raise ValueError(
            "malformed_row %s is not an object with a rows list"
            % _echo(path))
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("malformed_row no rows list in %s"
                         % _echo(path))
    if len(rows) > MAX_ROWS:
        raise ValueError(
            "input_bound %s carries over the %s row bound"
            % (_echo(path), MAX_ROWS))
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                "malformed_row row %s in %s is not an object"
                % (index, _echo(path)))
        if not isinstance(row.get("id"), str) or not row["id"].strip():
            raise ValueError(
                "malformed_row row %s in %s has no usable id"
                % (index, _echo(path)))
    return data, rows


def _refuse_duplicates(rows, source):
    seen = set()
    for row in rows:
        if row["id"] in seen:
            raise ValueError(
                "duplicate_row %s in %s. One row id, one truth; a "
                "second entry cannot quietly overwrite the first."
                % (_echo(row["id"]), _echo(source)))
        seen.add(row["id"])


def _is_unknown_verbatim(text):
    return not text or UNKNOWN_VERBATIM in _fold_text(str(text).lower())


def _derive_rows(matrix_rows, registry_rows):
    """Rows from matrix bytes, enriched by registry bytes.

    Exact words are never silently overwritten in either direction.
    A real registry quote enriches an unknown matrix side. An unknown
    registry marker never replaces a real matrix quote. Any real
    disagreement, and unknown registry over real matrix, is a named
    conflict kept visible until a human settles it.
    """
    by_id = {}
    for row in matrix_rows:
        if not isinstance(row.get("exact_directive_words"), str) \
                or not row["exact_directive_words"].strip():
            raise ValueError(
                "malformed_row row %s carries no "
                "exact_directive_words; the exact words field is "
                "required, unknown verbatim included"
                % _echo(row["id"]))
        by_id[row["id"]] = {
            "id": row["id"],
            "directive": row.get("directive", ""),
            "exact_directive_words": row.get("exact_directive_words", ""),
            "date_source": row.get("date_source", ""),
            "status": row.get("status", "unproven"),
            "owner": row.get("owner", ""),
        }
    registry_conflicts = []
    for row in registry_rows:
        entry = by_id.setdefault(row["id"], {"id": row["id"],
                                             "status": "unproven"})
        for field in ("directive", "exact_directive_words", "date_source",
                      "scope", "superseded_by"):
            if not row.get(field):
                continue
            if field == "exact_directive_words":
                matrix_unknown = _is_unknown_verbatim(entry.get(field))
                registry_unknown = _is_unknown_verbatim(row[field])
                if not matrix_unknown and registry_unknown:
                    registry_conflicts.append({
                        "row_id": row["id"], "field": field,
                        "matrix_value": entry[field],
                        "registry_value": row[field]})
                    continue
                if (not matrix_unknown and not registry_unknown
                        and entry[field] != row[field]):
                    registry_conflicts.append({
                        "row_id": row["id"], "field": field,
                        "matrix_value": entry[field],
                        "registry_value": row[field]})
                    continue
                if not matrix_unknown:
                    continue
            entry[field] = row[field]
    return [by_id[key] for key in sorted(by_id)], registry_conflicts


def pack_sha256(pack):
    """Hash of the pack body, excluding its own hash field.

    This catches a pack edited after build. It is not a signature:
    anyone can recompute it. The gate wiring therefore supplies the
    expected pack hash recorded outside agent-writable files at
    build time. That recorded hash is the one binding shape. An
    earlier independent set of expected heads, paths, owners and
    metadata was dropped in the lane 320 repair: it never bound pack
    generation time, registry identity or artefact hashes, so a
    rehashed doctored pack passed it. Check and verify-ack refuse
    pack_binding_missing without a well-shaped expected pack hash.
    The recorded hash is what makes the pack trustworthy; the
    embedded hash alone proves only that nobody edited it carelessly.
    An unhashable shape, circular, set, bytes, mixed keys, deep
    nesting or non-finite numbers, returns no hash, and callers
    refuse it by name instead of crashing.
    """
    if not isinstance(pack, dict) or not _plain_shape_ok(pack):
        return None
    body = {k: v for k, v in pack.items() if k != "pack_sha256"}
    try:
        canonical = json.dumps(body, sort_keys=True,
                               separators=(",", ":"),
                               ensure_ascii=False)
        return hashlib.sha256(
            canonical.encode("utf-8")).hexdigest()
    except (ValueError, UnicodeEncodeError, RecursionError):
        # Every unserialisable shape returns no hash, and callers
        # refuse it by name instead of crashing.
        return None


PACK_HASH_SHAPE = re.compile(r"^[0-9a-f]{64}$")


def _binding_hash(value):
    """The expected pack hash, or None when the shape is junk. An
    empty string, list, false, zero, short or uppercase value is no
    binding at all, never a supplied one."""
    if isinstance(value, str) and PACK_HASH_SHAPE.match(value):
        return value
    return None


def _str_set(value):
    """Set of strings, or None when the shape is malformed. Only
    bounded list, tuple and set shapes read; a generator or any
    other iterable refuses instead of materialising without
    bound, and membership stays safe against unhashable values.
    Every item runs the plain shape guard, so a lone surrogate
    identity refuses here instead of riding into a pack that
    hashes nothing."""
    if not isinstance(value, (list, tuple, set, frozenset)):
        return None
    if len(value) > MAX_ROWS:
        return None
    if not all(isinstance(item, str) and _plain_shape_ok(item)
               for item in value):
        return None
    return set(value)


def _plain_path(value):
    """A bounded plain string path, or None for every other shape.
    An honest path-like value converts to text, so a Path matrix
    path builds the same pack as its string spelling. A bytes,
    integer or list path riding inside a pack hashes nothing or
    crashes the bounded read unnamed; a lone surrogate path does
    the same. A NUL or control character path crashes the bounded
    read with a bare embedded null byte message, so it refuses
    here too. The full control class refuses, C0, DEL and C1
    alike: a C1 shape such as U+0085 in a recorded path is the
    same hostile shape as a C0 one. Paths refuse by name at the
    caller instead."""
    if isinstance(value, os.PathLike):
        try:
            value = os.fspath(value)
        except Exception:
            return None
    if isinstance(value, str) and value and _plain_shape_ok(value) \
            and not any(ord(ch) < 32 or 127 <= ord(ch) <= 159
                        for ch in value):
        return value
    return None


def _safe_rows(pack):
    """Pack registry rows as a bounded list of row objects, or an
    empty list for every other shape. Iterating a doctored
    registry_rows value directly crashed the check; this reader
    is the one safe path."""
    rows = pack.get("registry_rows") if isinstance(pack, dict) else None
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        return []
    return [row for row in rows
            if isinstance(row, dict)
            and isinstance(row.get("id"), str)]


PLACEHOLDER_OWNER_TOKENS = frozenset({
    "tbd", "tbc", "unknown", "none", "na", "placeholder",
    "unassigned", "someone", "anyone", "somebody", "anybody",
    "whoever", "pending", "vacant",
})
# Placeholder tokens with the plural inflections _is_placeholder_token
# accepts, as finite forms for the same per position judging.
PLACEHOLDER_OWNER_FORMS = tuple(
    form for token in sorted(PLACEHOLDER_OWNER_TOKENS)
    for form in (token, token + "s", token + "es") + (
        (token[:-1] + "ies",) if token.endswith("y") else ()))
PLACEHOLDER_OWNER_PHRASES = (
    "awaiting assignment", "awaiting confirmation",
    "not yet assigned", "not assigned", "to be named",
    "to be decided", "to confirm",
)
def _word_trie(words, prefixes=()):
    """Listed words as a letter trie for per position judging.
    A node carries a terminal mark when a listed word ends
    there and a prefix mark when a prefix family stem ends
    there, so one walk over a joined shape finds either with
    each digit position read either way, and no reading is
    ever multiplied out per digit."""
    root = {}
    for word in words:
        node = root
        for letter in word:
            node = node.setdefault(letter, {})
        node[""] = True
    for stem in prefixes:
        node = root
        for letter in stem:
            node = node.setdefault(letter, {})
        node["\0"] = True
    return root


_RESTRICTION_TRIE = _word_trie(
    RESTRICTION_WORD_FORMS, RESTRICTION_WORD_PREFIXES)
_PLACEHOLDER_TRIE = _word_trie(PLACEHOLDER_OWNER_FORMS)
_PLACEHOLDER_PHRASE_TRIE = _word_trie(
    [phrase.replace(" ", "")
     for phrase in PLACEHOLDER_OWNER_PHRASES])
BARE_ROLE_OWNERS = frozenset({
    "owner", "lane", "team", "the owner", "the lane", "the team",
    "a owner", "a lane", "a team", "an owner", "an lane", "an team",
})
LANE_ONLY_OWNER = re.compile(r"^lane\s*\d+$")


def _owner_tokens(text):
    """Owner words after the unicode fold, with separators read
    as spaces and runs of single letters joined, so t.b.d. and
    t/b/d judge as the token they spell. A digit suffix on a
    token does not rescue it, so tbd123 still reads tbd."""
    folded = _fold_text(str(text).lower())
    words = re.findall(r"[a-z]+|\d+", folded)
    tokens = []
    run = []
    for word in words:
        if len(word) == 1 and word.isalpha():
            run.append(word)
            continue
        if run:
            tokens.append("".join(run))
            run = []
        tokens.append(word)
    if run:
        tokens.append("".join(run))
    return tokens


def _letter_tokens(tokens):
    """Tokens with digit filler dropped: digit-only tokens and
    digit suffixes on chunk tokens. A digit between chunks hides
    a listed word from a joining scan while a reader still sees
    the word whole, so every joining scan drops the filler
    first, the owner scan, the owner phrase check and the
    restriction scan alike."""
    letter_tokens = [token.rstrip("0123456789") for token in tokens]
    return [token for token in letter_tokens if token]


_DIGIT_LOOKALIKES = {"0": "o", "3": "e", "4": "a", "5": "s",
                     "7": "t", "8": "b", "9": "g"}


def _lookalike_stream(tokens, one_reading, six_reading="g",
                      collapse_limit=0):
    """One lookalike stream: each digit token expands digit by
    digit as the letters the digits spell, with the digit 1 read
    as one_reading and the digit 6 read as six_reading, so b10ck
    spells block, fl00r spells floor, t8d spells tbd and
    blockin6 spells blocking. A digit with no letter reading
    drops out of the expansion. An expansion longer than the
    joining cap can join to no listed word, so it drops out
    whole instead of stretching the scan, exactly as digit
    filler drops on the dropped stream. With a collapse limit,
    a run of one repeated digit-derived letter reads as at
    most that many of the letter across token boundaries and
    inside a mixed run, so bl00ck, bl 0 0 ck and b100ck spell
    block at a limit of one and a long zero run still spells
    floor at a limit of two, beside the expanded reading.
    The cap judges the collapsed expansion, so a repeated
    digit run of any length still reads as its collapsed
    letters, and the scan stays linear on hostile token
    counts because building stops at the cap."""
    stream = []
    last_digit_letter = None
    last_digit_run = 0
    for token in tokens:
        if token.isdigit():
            letters = []
            for digit in token:
                if digit == "1":
                    letter = one_reading
                elif digit == "6":
                    letter = six_reading
                else:
                    letter = _DIGIT_LOOKALIKES.get(digit, "")
                if not letter:
                    continue
                if collapse_limit and len(letters) >= collapse_limit \
                        and all(ch == letter
                                for ch in letters[-collapse_limit:]):
                    continue
                letters.append(letter)
                if len(letters) > 24:
                    break
            if len(letters) > 24:
                continue
            expanded = "".join(letters)
            boundary_run = 0
            if collapse_limit and expanded and \
                    last_digit_letter == expanded[0]:
                boundary_run = last_digit_run
                keep = max(0, collapse_limit - boundary_run)
                run = len(expanded) - \
                    len(expanded.lstrip(expanded[0]))
                if keep < run:
                    expanded = expanded[run - keep:]
            if expanded:
                stream.append(expanded)
                trailing = len(expanded) - \
                    len(expanded.rstrip(expanded[-1]))
                if trailing == len(expanded) and boundary_run:
                    trailing += boundary_run
                last_digit_letter = expanded[-1]
                last_digit_run = trailing
            elif letters:
                last_digit_letter = letters[-1]
                last_digit_run = collapse_limit
        else:
            alpha = token.rstrip("0123456789")
            if alpha:
                stream.append(alpha)
                last_digit_letter = None
                last_digit_run = 0
    return stream


def _scan_token_streams(tokens):
    """Token streams a joining scan judges: digit filler dropped,
    and digit lookalikes read as the letters they spell, so
    bl 0 ck states block and s0mebody spells somebody while
    ca1 ps2 still spells caps on the dropped stream. The digit
    1 spells both l and i to a reader, b10ck and f1lter alike,
    and the digit 6 spells both g and b, blockin6 and some6ody
    alike, so both readings of each judge in bounded streams
    beside the dropped one, expanded and repeated digit
    collapsed, never a stream per digit. A word where one digit
    spells one letter early and another late, 6lockin6 or
    b1ack11st, matches no fixed reading stream, so the per
    position matcher below judges those joined shapes beside
    these streams, with 9 read as q beside g there. Honest
    numbered text joins to no listed word on any stream."""
    streams = [_letter_tokens(tokens)]
    for one_reading in ("l", "i"):
        for six_reading in ("g", "b"):
            for collapse_limit in (0, 1, 2):
                lookalike = _lookalike_stream(
                    tokens, one_reading, six_reading,
                    collapse_limit)
                if lookalike not in streams:
                    streams.append(lookalike)
    return tuple(streams)


# Digit positions with both readings a reader sees: 1 spells l
# and i, 6 spells g and b, 9 spells g and q. Every other digit
# keeps the single reading in _DIGIT_LOOKALIKES, and 2 has none.
_DIGIT_READINGS = {"1": "li", "6": "gb", "9": "gq"}


def _ambiguous_chunks(tokens, collapse_limit=0):
    """Token chunks as letter units, each unit the readings that
    position can spell, so a joined shape judges per position
    against a listed word: 6lockin6 spells blocking with the
    first 6 read as b and the last as g, b1ack11st spells
    blacklist with 1 read as l, then i, then l, and 9uota
    spells quota with 9 read as q. With a collapse limit, a
    repeated run that involves a digit-derived letter reads as
    at most that many of the letter however the run is spelled,
    alpha beside digit and digit beside alpha alike, so b1o0ck
    and b10ock spell block at a limit of one and fl00or spells
    floor at a limit of two. The merged run keeps only the
    readings every unit in it shares, so 6 beside an alpha g
    merges to g alone and can never then read as b. A repeated
    alpha run with no digit in it never merges, so the double
    letter in unassigned stays whole. Building is one pass over
    the tokens, so the scan stays linear on hostile counts."""
    units = []
    for chunk_id, token in enumerate(tokens):
        if token.isdigit():
            for digit in token:
                readings = _DIGIT_READINGS.get(digit) or \
                    _DIGIT_LOOKALIKES.get(digit, "")
                if readings:
                    units.append((readings, chunk_id, True))
        else:
            for letter in token.rstrip("0123456789"):
                units.append((letter, chunk_id, False))
    if collapse_limit:
        merged = []
        start = 0
        while start < len(units):
            end = start
            shared = units[start][0]
            has_digit = units[start][2]
            while end + 1 < len(units):
                narrowed = "".join(
                    letter for letter in shared
                    if letter in units[end + 1][0])
                if not narrowed:
                    break
                end += 1
                shared = narrowed
                has_digit = has_digit or units[end][2]
            if end > start and has_digit:
                readings = shared
                merged.extend(
                    [(readings, units[start][1], True)] *
                    min(collapse_limit, end - start + 1))
            else:
                merged.extend(units[start:end + 1])
            start = end + 1
        units = merged
    chunks = []
    for readings, chunk_id, _digit in units:
        if chunks and chunks[-1][0] == chunk_id:
            chunks[-1][1].append(readings)
        else:
            chunks.append((chunk_id, [readings]))
    return [tuple(chunk) for _chunk_id, chunk in chunks]


def _ambiguous_needed(tokens):
    """True when per position judging can add anything the fixed
    reading streams cannot already see: a digit with both
    readings, or a repeated run split between an alpha chunk
    and a digit chunk. Honest hostile text with neither, zz 0
    repeated, skips the matcher whole instead of paying for a
    second scan that can only repeat the fixed verdict."""
    previous = None
    previous_digit = False
    for token in tokens:
        if token.isdigit():
            if any(digit in _DIGIT_READINGS for digit in token):
                return True
            readings = [_DIGIT_LOOKALIKES.get(digit, "")
                        for digit in token]
            readings = [reading for reading in readings if reading]
            if previous and not previous_digit and readings and \
                    previous[-1] in readings[0]:
                return True
            previous = "".join(readings) or None
            previous_digit = True
        else:
            alpha = token.rstrip("0123456789")
            if previous and previous_digit and alpha and \
                    alpha[0] in previous[-1]:
                return True
            previous = alpha or None
            previous_digit = False
    return False


def _ambiguous_joined_hit(tokens, cap, trie):
    """True when a joined shape inside the cap spells a listed
    word with each digit position read either way, expanded and
    repeated run collapsed beside each other. Adjacent chunks
    join while the joined length stays inside the cap, every
    chunk contributes at least one unit, and one trie walk per
    start follows both readings of a digit position without
    multiplying readings out, so the scan stays linear on
    hostile token counts with no stream per digit. A collapse
    stream identical to one already judged is skipped."""
    if not _ambiguous_needed(tokens):
        return False
    seen = []
    for collapse_limit in (0, 1, 2):
        chunks = _ambiguous_chunks(tokens, collapse_limit)
        if chunks in seen:
            continue
        seen.append(chunks)
        for start in range(len(chunks)):
            nodes = [trie]
            prefix_seen = False
            length = 0
            for end in range(start, len(chunks)):
                if length + len(chunks[end]) > cap:
                    break
                length += len(chunks[end])
                for unit in chunks[end]:
                    following = []
                    for node in nodes:
                        for letter in unit:
                            child = node.get(letter)
                            if child is not None and not any(
                                    child is kept
                                    for kept in following):
                                following.append(child)
                    nodes = following
                    if any("\0" in node for node in nodes):
                        prefix_seen = True
                    if not nodes and not prefix_seen:
                        break
                if prefix_seen or any("" in node for node in nodes):
                    return True
                if not nodes:
                    break
    return False


def _ambiguous_phrase_hit(tokens, trie):
    """True when a listed phrase spells flat across the units
    with each digit position read either way, so a placeholder
    phrase hidden by digit lookalikes still refuses. One trie
    walk per start over the flat units, stopping at the first
    position that cannot spell a phrase letter, and a collapse
    stream identical to one already judged is skipped."""
    if not _ambiguous_needed(tokens):
        return False
    seen = []
    for collapse_limit in (0, 1, 2):
        units = [unit for chunk in
                 _ambiguous_chunks(tokens, collapse_limit)
                 for unit in chunk]
        if units in seen:
            continue
        seen.append(units)
        for start in range(len(units)):
            nodes = [trie]
            for unit in units[start:start + 24]:
                following = []
                for node in nodes:
                    for letter in unit:
                        child = node.get(letter)
                        if child is not None and not any(
                                child is kept
                                for kept in following):
                            following.append(child)
                nodes = following
                if not nodes:
                    break
                if any("" in node for node in nodes):
                    return True
    return False


def _answerable_owner(owner):
    """An owner who can be held to the deferral after a lane closes.
    A placeholder token anywhere is still a placeholder, so
    TBD (owner), unknown owner and catalogue owner pending all
    refuse: moving the placeholder after a role word names nobody.
    A lane reference alone, such as lane 999, names nobody once
    the lane closes and refuses unless a person or standing role
    is also named, as in catalogue owner or a real name. Bare role
    phrases, the team or the owner, name nobody either.
    Placeholder shapes refuse even when a matrix row or a doctored
    pack records them. Unicode folds first, so zero width,
    fullwidth, homoglyph and default ignorable spellings, dotted
    or slashed single letters, split token spellings, digit
    filler between phrase words, plural
    inflections including somebodies and anybodies, and synonyms
    such as somebody, anybody and whoever judge as the
    placeholder they spell.
    Honest shapes keep passing: Alex Morgan, catalogue owner,
    team lead, Xavier owner, pendingford owner, unknownson owner.
    Synonym coverage is a bounded shape limit: this check judges
    identity shape, never truth, and the coordinator still
    verifies that a recorded role is real."""
    if not isinstance(owner, str) or len(owner) > MAX_STRING:
        return False
    if len(owner.strip()) < 3:
        return False
    tokens = _owner_tokens(owner)
    if not tokens:
        # A name in a script with no Latin letters names somebody
        # as surely as a Latin name; only shape is judged here.
        return any(ch.isalpha() for ch in _fold_text(owner))
    joined = " ".join(tokens)
    joined_flat = "".join(tokens)
    if joined in BARE_ROLE_OWNERS or joined_flat in {
            role.replace(" ", "") for role in BARE_ROLE_OWNERS}:
        return False
    if LANE_ONLY_OWNER.match(joined):
        return False
    # Placeholder phrases judge on the digit-dropped joined forms
    # too: awaiting 1 assignment and to 1 be 2 named spell the
    # listed phrase with digit filler doing the hiding.
    streams = _scan_token_streams(tokens)
    joined_forms = [joined, joined_flat]
    for stream in streams:
        joined_forms.append(" ".join(stream))
        joined_forms.append("".join(stream))
    for phrase in PLACEHOLDER_OWNER_PHRASES:
        if any(phrase in form or
               phrase.replace(" ", "") in form
               for form in joined_forms):
            return False
    for token in tokens:
        base = token.rstrip("0123456789")
        if base and set(base) == {"x"}:
            return False
        if _is_placeholder_token(base):
            return False
    # Split token spellings judge as the listed word they spell:
    # unk nown, some body and place holder refuse, while honest
    # pendingford and unknownson keep passing because the joined
    # shape is no listed word. Adjacent tokens join while the
    # joined length stays inside the cap, with no fixed chunk
    # count: a listed word split into five chunks is the same
    # evasion as four. Digit-only tokens drop out before joining
    # so they cannot stretch the scan, and every joined token
    # contributes at least one character, so the cap keeps the
    # scan linear on hostile token counts.
    for letter_tokens in streams:
        for start in range(len(letter_tokens)):
            joined_token = ""
            for end in range(start, len(letter_tokens)):
                joined_token += letter_tokens[end]
                if len(joined_token) > 13:
                    break
                if _is_placeholder_token(joined_token):
                    return False
    # Per position beside the fixed streams: a placeholder word
    # or phrase where one digit spells one letter early and
    # another late matches no fixed reading stream, so joined
    # shapes judge each digit position either way inside the
    # same cap, and phrases judge flat the same way.
    if _ambiguous_joined_hit(tokens, 13, _PLACEHOLDER_TRIE):
        return False
    if _ambiguous_phrase_hit(tokens, _PLACEHOLDER_PHRASE_TRIE):
        return False
    return True


def _is_placeholder_token(base):
    """One token against the placeholder list, plural inflections
    included: unknowns, placeholders, somebodies and anybodies
    judge as the placeholder they spell."""
    if base in PLACEHOLDER_OWNER_TOKENS:
        return True
    if base.endswith("ies") and \
            base[:-3] + "y" in PLACEHOLDER_OWNER_TOKENS:
        return True
    if base.endswith("es") and \
            base[:-2] in PLACEHOLDER_OWNER_TOKENS:
        return True
    if base.endswith("s") and \
            base[:-1] in PLACEHOLDER_OWNER_TOKENS:
        return True
    return False


def build_pack(matrix_path, artefact_paths=(), heads=None,
               generation_state=None, summary_text="",
               registry_path=None, recorded_owners=(),
               recorded_coordinators=()):
    """Freeze what a compacted agent must reread before continuing.

    A missing artefact refuses the build. A pack that hashes nothing
    proves nothing, and null matching null in the check was a bypass.
    recorded_owners names owners the coordinator has recorded for
    deferrals, beside each row's own owner. recorded_coordinators
    names coordinator identities allowed to countersign a defer-all
    plan. Both lists ride inside the pack hash, so the expected pack
    hash recorded outside agent-writable files binds them; editing
    either list and rehashing fails that recorded hash.
    Every input riding inside the pack runs the plain shape guard
    first, and matrix, registry and artefact paths must be
    bounded plain strings: a hostile shape refuses by name here
    instead of building a pack that hashes nothing.
    """
    if not isinstance(artefact_paths, (list, tuple)) \
            or len(artefact_paths) > MAX_ARTEFACTS:
        raise ValueError(
            "input_bound artefact count is over the %s bound"
            % MAX_ARTEFACTS)
    owners = _str_set(list(recorded_owners)) \
        if isinstance(recorded_owners, (list, tuple, set)) else None
    coordinators = _str_set(list(recorded_coordinators)) \
        if isinstance(recorded_coordinators, (list, tuple, set)) \
        else None
    if owners is None or coordinators is None:
        raise ValueError(
            "malformed_pack recorded owners and coordinators must "
            "be bounded lists of identity strings")
    plain_matrix_path = _plain_path(matrix_path)
    plain_registry_path = _plain_path(registry_path) \
        if registry_path is not None else None
    if plain_matrix_path is None \
            or (registry_path is not None
                and plain_registry_path is None):
        raise ValueError(
            "malformed_pack matrix and registry paths must be "
            "bounded plain strings")
    matrix_path = plain_matrix_path
    registry_path = plain_registry_path
    if not isinstance(summary_text, str) \
            or not _plain_shape_ok(summary_text) \
            or not isinstance(heads, (dict, type(None))) \
            or not _plain_shape_ok(heads or {}) \
            or not isinstance(generation_state, (dict, type(None))) \
            or not _plain_shape_ok(generation_state or {}):
        raise ValueError(
            "malformed_pack summary, heads and generation state "
            "must be bounded plain shapes")
    matrix, matrix_rows = _load_rows(matrix_path)
    _refuse_duplicates(matrix_rows, matrix_path)
    registry_rows = []
    registry_record = None
    if registry_path is not None:
        _, registry_rows = _load_rows(registry_path)
        _refuse_duplicates(registry_rows, registry_path)
        registry_record = {
            "path": registry_path,
            "sha256": _sha256_file(registry_path, MAX_INPUT_BYTES)}
    rows, registry_conflicts = _derive_rows(matrix_rows, registry_rows)
    artefacts = []
    for raw_path in artefact_paths:
        path = _plain_path(raw_path)
        if path is None or not os.path.isfile(path):
            raise ValueError(
                "artefact_missing %s. Refusing to build a pack over "
                "bytes that do not exist." % _echo(raw_path))
        artefacts.append({
            "path": path,
            "exists": True,
            "bytes": os.path.getsize(path),
            "sha256": _sha256_file(path),
        })
    pack = {
        "schema": SCHEMA,
        "generated_at_wat": _now_wat(),
        "summary": {"text": summary_text, "authoritative": False,
                    "label": SUMMARY_LABEL},
        "matrix": {
            "path": matrix_path,
            "sha256": _sha256_file(matrix_path, MAX_INPUT_BYTES),
            "generation_checked": matrix.get("generation_checked"),
            "gate_rule": matrix.get("gate_rule", ""),
            "status_counts": matrix.get("status_counts", {}),
        },
        "registry": registry_record,
        "registry_conflicts": registry_conflicts,
        "recorded_owners": sorted(owners),
        "recorded_coordinators": sorted(coordinators),
        "registry_rows": rows,
        # Unknown status is required, fail-closed. Only a row proven
        # in so many words leaves the required set; a typo cannot
        # empty it.
        "required_row_ids": [r["id"] for r in rows
                             if r.get("status") != "proven"],
        "artefacts": artefacts,
        "heads": heads or {},
        "generation_state": generation_state or {},
    }
    pack["pack_sha256"] = pack_sha256(pack)
    if pack["pack_sha256"] is None:
        # A built pack always carries a real hash. Anything that
        # slipped past the input guards refuses by name here
        # instead of handing back a pack that can never verify.
        raise ValueError(
            "malformed_pack built pack is not a bounded plain "
            "shape, so it carries no pack hash")
    return pack


def _finding(code, message, row_id=None):
    """One finding, bounded and cleaned at the shared root, so no
    message path can echo hostile text without a cap."""
    finding = {"code": code, "message": _echo(message, MESSAGE_CAP)}
    if row_id:
        finding["row_id"] = _echo(row_id, 120)
    return finding


def _parse_wat(value):
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=LAGOS)
    return parsed


def _required_ids(pack):
    """Required rows recomputed from row status, never trusted from
    the pack list alone. A doctored empty list cannot empty the set,
    and an unknown status counts as required. A doctored
    registry_rows shape reads through the safe row reader and
    refuses by name in _check_pack, never crashes here."""
    computed = {r["id"] for r in _safe_rows(pack)
                if r.get("status") != "proven"}
    listed = _str_set(pack.get("required_row_ids") or []) \
        if isinstance(pack, dict) else None
    return computed | (listed or set())


def _check_pack(pack, now=None, max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
                expected_pack_sha256=None):
    """A stale or doctored pack authorises nothing.

    Returns (findings, derived_rows). Derived rows are re-derived
    from the verified matrix and registry files, never trusted from
    the pack copy, so editing pack rows to proven cannot empty the
    required set while the matrix hash still verifies. Hostile
    shapes refuse by name: the plain shape guard runs first, count
    bounds are named, and when the recorded pack hash is missing
    or mismatched the check stops before hashing any matrix,
    registry or artefact path named inside the untrusted pack, so
    a doctored pack cannot force disk work or leak hash answers.
    """
    findings = []
    if not isinstance(pack, dict):
        return [_finding("malformed_pack",
                         "Pack is not an object. Rebuild it.")], None
    if now is not None and not isinstance(now, datetime):
        findings.append(_finding(
            "malformed_input",
            "Check time is not a datetime. Supply a Nigerian time."))
    now = _coerce_now(now)
    age_limit = _valid_max_age(max_age_hours)
    if age_limit is None:
        findings.append(_finding(
            "malformed_input",
            "Pack age limit %s is not a finite non-negative hour "
            "count." % _echo(max_age_hours)))
        age_limit = DEFAULT_MAX_PACK_AGE_HOURS
    if not _plain_shape_ok(pack):
        findings.append(_finding(
            "malformed_pack",
            "Pack is not a bounded plain shape. Circular, set, "
            "bytes, mixed key, deeply nested, oversize string or "
            "non-finite values refuse by name. Rebuild the pack."))
        return findings, None
    if pack.get("schema") != SCHEMA:
        findings.append(_finding(
            "pack_schema",
            "Pack schema is %s, not %s. Rebuild the pack with the "
            "current checker." % (_echo(pack.get("schema")), SCHEMA)))
    computed_hash = pack_sha256(pack)
    embedded_ok = bool(pack.get("pack_sha256")) and \
        pack.get("pack_sha256") == computed_hash
    if not pack.get("pack_sha256"):
        findings.append(_finding(
            "pack_hash_missing",
            "Pack carries no pack hash. Rebuild it; an unbound pack "
            "can be edited field by field."))
    elif not embedded_ok:
        findings.append(_finding(
            "pack_hash_mismatch",
            "Pack contents changed after build. The embedded hash "
            "does not match the pack body. Rebuild the pack."))
    binding_hash = _binding_hash(expected_pack_sha256)
    binding_ok = binding_hash is not None and \
        binding_hash == computed_hash
    if binding_hash is None:
        findings.append(_finding(
            "pack_binding_missing",
            "No coordinator binding supplied. Supply the expected "
            "pack hash recorded outside agent-writable files at "
            "build time, as 64 lowercase hex characters. An empty, "
            "short, uppercase or non-text value is no binding. "
            "Without the recorded hash anyone can edit and rehash "
            "the pack and pass, including refreshing its generation "
            "time, enriching registry words or updating artefact "
            "hashes after changing the bytes."))
    elif not binding_ok:
        findings.append(_finding(
            "pack_hash_mismatch",
            "Pack hash does not match the coordinator-supplied "
            "expected pack hash recorded outside agent-writable "
            "files. This is not the pack the coordinator froze."))
    # Pack named files are hashed only under a binding that
    # verifies. Structural shape checks below still run, so a
    # malformed artefact record refuses by name either way.
    hash_pack_files = embedded_ok and binding_ok
    summary = pack.get("summary")
    if not isinstance(summary, dict) or summary.get("authoritative") is not False:
        findings.append(_finding(
            "summary_basis",
            "Pack summary is not marked non-authoritative. A summary "
            "is an interpretation and cannot authorise continuation."))
    generated = _parse_wat(pack.get("generated_at_wat"))
    if generated is None:
        findings.append(_finding(
            "pack_stale",
            "Pack carries no readable Nigerian generation time. "
            "Rebuild it at the handoff."))
    elif generated > now + timedelta(minutes=5):
        findings.append(_finding(
            "pack_stale",
            "Pack generation time %s is in the future. Rebuild it."
            % _echo(pack.get("generated_at_wat"))))
    elif now - generated > timedelta(hours=age_limit):
        findings.append(_finding(
            "pack_stale",
            "Pack was generated %s, older than the named %s hour "
            "limit. The coordinator rebuilds the pack at every "
            "compaction handoff and generation change."
            % (_echo(pack.get("generated_at_wat")), age_limit)))
    pack_rows = pack.get("registry_rows")
    if not isinstance(pack_rows, list):
        findings.append(_finding(
            "malformed_pack", "Pack registry_rows is not a list."))
        pack_rows = []
    elif len(pack_rows) > MAX_ROWS:
        findings.append(_finding(
            "malformed_pack",
            "Pack registry_rows is over the %s row bound."
            % MAX_ROWS))
        pack_rows = []
    for field, bound in (("artefacts", MAX_ARTEFACTS),
                         ("required_row_ids", MAX_ROWS),
                         ("recorded_owners", MAX_ROWS),
                         ("recorded_coordinators", MAX_ROWS)):
        value = pack.get(field)
        if isinstance(value, list) and len(value) > bound:
            findings.append(_finding(
                "malformed_pack",
                "Pack %s is over the %s count bound."
                % (field, bound)))
    seen = set()
    for row in pack_rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            findings.append(_finding(
                "malformed_pack",
                "Pack carries a registry row with no usable id."))
            continue
        if row["id"] in seen:
            findings.append(_finding(
                "duplicate_row",
                "Pack carries row %s twice. One row id, one truth."
                % _echo(row["id"]), row["id"]))
        seen.add(row["id"])
    matrix = pack.get("matrix") if isinstance(pack.get("matrix"), dict) else {}
    matrix_ok = False
    if not hash_pack_files:
        pass
    elif matrix.get("path"):
        if not isinstance(matrix["path"], str) or not os.path.isfile(
                matrix["path"]):
            findings.append(_finding(
                "matrix_stale",
                "Matrix file %s in the pack no longer exists. "
                "Rebuild the pack." % _echo(matrix["path"])))
        else:
            try:
                matrix_hash = _sha256_file(
                    matrix["path"], MAX_INPUT_BYTES)
            except (OSError, ValueError) as exc:
                matrix_hash = None
                findings.append(_finding(
                    "matrix_stale",
                    "Matrix file %s cannot be verified: %s"
                    % (_echo(matrix["path"]), _echo(exc))))
            if matrix_hash is not None and \
                    matrix_hash != matrix.get("sha256"):
                findings.append(_finding(
                    "matrix_stale",
                    "Matrix file %s changed after the pack was "
                    "built. Rebuild the pack from current bytes."
                    % _echo(matrix["path"])))
            elif matrix_hash is not None:
                matrix_ok = True
    else:
        findings.append(_finding(
            "matrix_stale", "Pack names no matrix file to verify."))
    registry = pack.get("registry")
    registry_ok = True
    if registry and hash_pack_files:
        if not isinstance(registry, dict) or not isinstance(
                registry.get("path"), str) or not os.path.isfile(
                registry.get("path", "")):
            registry_ok = False
            findings.append(_finding(
                "registry_conflict",
                "Registry file %s in the pack no longer exists. "
                "Rebuild the pack."
                % _echo(registry.get("path")
                        if isinstance(registry, dict) else registry)))
        else:
            try:
                registry_hash = _sha256_file(
                    registry["path"], MAX_INPUT_BYTES)
            except (OSError, ValueError) as exc:
                registry_hash = None
                registry_ok = False
                findings.append(_finding(
                    "registry_conflict",
                    "Registry file %s cannot be verified: %s"
                    % (_echo(registry["path"]), _echo(exc))))
            if registry_hash is not None and \
                    registry_hash != registry.get("sha256"):
                registry_ok = False
                findings.append(_finding(
                    "registry_conflict",
                    "Registry file %s changed after the pack was "
                    "built. Rebuild the pack."
                    % _echo(registry["path"])))
    derived_rows = None
    if matrix_ok and registry_ok:
        try:
            _, matrix_rows = _load_rows(matrix["path"])
            _refuse_duplicates(matrix_rows, matrix["path"])
            registry_rows = []
            if registry:
                _, registry_rows = _load_rows(registry["path"])
                _refuse_duplicates(registry_rows, registry["path"])
            derived_rows, derived_conflicts = _derive_rows(
                matrix_rows, registry_rows)
        except (OSError, ValueError) as exc:
            findings.append(_finding(
                "pack_row_mismatch",
                "Matrix or registry rows cannot be re-derived from "
                "the verified files: %s" % _echo(exc)))
            derived_rows = None
    if derived_rows is not None:
        derived_by_id = {r["id"]: r for r in derived_rows}
        pack_by_id = {r["id"]: r for r in pack_rows
                      if isinstance(r, dict)
                      and isinstance(r.get("id"), str)}
        for row_id in sorted(set(derived_by_id) | set(pack_by_id)):
            derived = derived_by_id.get(row_id)
            packed = pack_by_id.get(row_id)
            if derived is None or packed is None:
                findings.append(_finding(
                    "pack_row_mismatch",
                    "Pack row %s does not match the rows re-derived "
                    "from the verified matrix and registry files."
                    % _echo(row_id), row_id))
                continue
            for field in ("directive", "exact_directive_words",
                          "date_source", "status", "owner", "scope",
                          "superseded_by"):
                if packed.get(field, "") != derived.get(field, ""):
                    findings.append(_finding(
                        "pack_row_mismatch",
                        "Pack row %s field %s is %s, but the "
                        "verified matrix and registry files derive "
                        "%s. The pack copy was edited after build."
                        % (_echo(row_id), field,
                           _echo(packed.get(field, "")),
                           _echo(derived.get(field, ""))), row_id))
        derived_required = {r["id"] for r in derived_rows
                            if r.get("status") != "proven"}
        if _str_set(pack.get("required_row_ids") or []) \
                != derived_required:
            findings.append(_finding(
                "pack_row_mismatch",
                "Pack required_row_ids do not match the required "
                "set re-derived from verified row status."))
        if (pack.get("registry_conflicts") or []) != derived_conflicts:
            findings.append(_finding(
                "registry_conflict",
                "Pack registry conflicts do not match the conflicts "
                "re-derived from the verified files."))
        for conflict in derived_conflicts:
            findings.append(_finding(
                "registry_conflict",
                "Registry and matrix carry different exact words "
                "for row %s. Settle which record is the recorded exact words "
                "before continuing; neither overwrites the other "
                "silently." % _echo(conflict.get("row_id")),
                conflict.get("row_id")))
    return findings, derived_rows


def _binding_ok(pack, expected_pack_sha256):
    """True only when embedded and recorded hashes both verify
    against the pack body. Pure computation over the pack shape,
    touches no pack named file."""
    if not isinstance(pack, dict) or not _plain_shape_ok(pack):
        return False
    computed = pack_sha256(pack)
    return bool(pack.get("pack_sha256")) and \
        pack.get("pack_sha256") == computed and \
        _binding_hash(expected_pack_sha256) == computed


def _check_artefacts(pack, checked, hash_files=True):
    """Artefact freshness is byte checking, not string matching.

    The current file is hashed in both check and acknowledgement
    paths. Changed bytes refuse artefact_stale even when the plan
    repeats the pack hash; a gone file refuses artefact_missing.
    When the recorded pack hash does not verify, hash_files is
    false: structural shape still refuses by name, but no pack
    named file is touched, so a doctored pack cannot force disk
    work or leak whether a named file matches a chosen hash.
    """
    findings = []
    if checked is not None and not isinstance(checked, list):
        return [_finding(
            "malformed_plan",
            "Artefact fields checked is not a list of path and "
            "hash records.")]
    if isinstance(checked, list) and len(checked) > MAX_ARTEFACTS:
        return [_finding(
            "malformed_plan",
            "Artefact fields checked is over the %s count bound."
            % MAX_ARTEFACTS)]
    checked_by_path = {}
    for entry in checked or []:
        if not isinstance(entry, dict) or not isinstance(
                entry.get("path"), str) or not entry.get("path"):
            findings.append(_finding(
                "malformed_plan",
                "Artefact check entry has no path. Name the file "
                "and hash actually read."))
            continue
        checked_by_path[entry["path"]] = entry.get("sha256")
    pack_artefacts = pack.get("artefacts")
    if not isinstance(pack_artefacts, list):
        findings.append(_finding(
            "malformed_pack", "Pack artefacts is not a list."))
        pack_artefacts = []
    elif len(pack_artefacts) > MAX_ARTEFACTS:
        findings.append(_finding(
            "malformed_pack",
            "Pack artefacts is over the %s count bound."
            % MAX_ARTEFACTS))
        pack_artefacts = []
    for artefact in pack_artefacts:
        if not isinstance(artefact, dict) or not isinstance(
                artefact.get("path"), str) or not artefact.get("path"):
            findings.append(_finding(
                "malformed_pack",
                "Pack carries an artefact with no path. Rebuild "
                "the pack over named bytes."))
            continue
        path = artefact["path"]
        if not artefact.get("exists") or not artefact.get("sha256"):
            findings.append(_finding(
                "artefact_missing",
                "Artefact %s is missing in the pack, with no hash. "
                "Null matching null proves nothing; rebuild the pack "
                "over bytes that exist." % _echo(path)))
        elif not hash_files:
            continue
        elif not os.path.isfile(path):
            findings.append(_finding(
                "artefact_missing",
                "Artefact %s no longer exists on disk. The pack "
                "froze bytes that are gone; rebuild it."
                % _echo(path)))
        else:
            try:
                current_hash = _sha256_file(path)
            except (OSError, ValueError) as exc:
                findings.append(_finding(
                    "artefact_stale",
                    "Artefact %s cannot be verified: %s"
                    % (_echo(path), _echo(exc))))
                continue
            if current_hash != artefact.get("sha256"):
                findings.append(_finding(
                    "artefact_stale",
                    "Artefact %s changed on disk after the pack was "
                    "built. Current bytes do not match the pack hash, "
                    "whatever hash the plan repeats." % _echo(path)))
            elif path not in checked_by_path:
                findings.append(_finding(
                    "artefact_not_checked",
                    "Artefact %s was not checked against the pack "
                    "hash. Done-so-far state must be read from "
                    "bytes, not memory." % _echo(path)))
            elif artefact.get("sha256") != checked_by_path[path]:
                findings.append(_finding(
                    "artefact_stale",
                    "Artefact %s hash does not match the pack. The "
                    "plan read stale bytes or different bytes."
                    % _echo(path)))
    return findings


def _deferral_problems(pack, entry, row):
    """A real deferral names a recorded owner, what it waits on, and
    when it is reviewed. Placeholder owner or reason is a dropped
    directive. Owner shape: the derived row's own owner, or an owner
    the coordinator recorded in the pack, which the recorded pack
    hash binds. A placeholder row owner from the matrix does not
    join the recorded set. Reason shape only: a named dependency or
    proof in a phrase. It never proves the dependency is real.
    """
    problems = []
    owner = entry.get("owner") or ""
    recorded = _str_set(pack.get("recorded_owners") or []) or set()
    if row and _answerable_owner(row.get("owner")):
        recorded.add(row["owner"])
    if not _answerable_owner(owner) or owner not in recorded:
        problems.append("owner %s is not an answerable recorded "
                        "owner; placeholder owners refuse"
                        % _echo(owner))
    reason = entry.get("reason") or ""
    if (len(str(reason).split()) < 3
            or not DEFERRAL_REASON_WORDS.search(str(reason))):
        problems.append("reason names no dependency, gate, decision "
                        "or proof it waits on")
    review = entry.get("review_point") or entry.get("expiry") or ""
    try:
        review_date = date.fromisoformat(str(review).strip()) \
            if isinstance(review, str) else None
    except ValueError:
        review_date = None
    if review_date is None:
        problems.append("no review point date")
    elif review_date < datetime.now(LAGOS).date():
        problems.append("review point %s is already past" % _echo(review))
    return problems


def _item_strings(value):
    """Every string key and value in a plan item, nested. A
    restriction in a title field or in a key such as
    maximum_two_legs_per_league is still a restriction; scanning
    one field only was the bypass. Numeric-only and plain-quantity
    caps carry no restriction word and are S4 structural territory,
    a named limit of this word scan. The walk is iterative and
    bounded by depth and node count, so a deeply nested item
    refuses by bound at the shape guard instead of recursing
    without limit here."""
    stack = [(value, 0)]
    budget = MAX_NODES
    while stack:
        current, depth = stack.pop()
        budget -= 1
        if budget < 0 or depth > MAX_DEPTH:
            return
        if isinstance(current, str):
            yield current
        elif isinstance(current, dict):
            for key, item in current.items():
                if isinstance(key, str) and key != "registry_id":
                    yield key
                stack.append((item, depth + 1))
        elif isinstance(current, (list, tuple)):
            for item in current:
                stack.append((item, depth + 1))


def _restriction_hit(text):
    """True when folded item text states a restriction. The
    unicode fold runs first, separators read as spaces, and
    inflections judge as their stem, so capped, limits, excludes,
    blocks, drops and upper bound refuse untraced, and zero width,
    fullwidth, default ignorable, split token or digit filler
    spellings cannot hide the word."""
    folded = _fold_text(str(text).lower())
    folded = re.sub(r"[_\-./\\]+", " ", folded)
    if RESTRICTION_WORDS.search(folded):
        return True
    # Split token spellings judge as the listed word they spell:
    # ca ps, lim its and up per bound state a restriction with
    # the separator doing the hiding. Adjacent tokens join while
    # the joined length stays inside the cap, with no fixed chunk
    # count: upper bound split into five chunks states the same
    # restriction as four. Digit filler drops before joining,
    # exactly as the owner scan does: no 1 more 2 than, ca1 ps2
    # and bl1 ac2 kl3 is4 t5 state the listed phrase with digits
    # doing the hiding. Every joined token contributes at
    # least one character, so the cap keeps the scan linear on
    # hostile text, and only a whole joined shape matching a
    # listed word or phrase refuses, never a substring of an
    # honest word.
    phrases = {"atmost", "nomorethan", "atleast", "upperbound",
               "lowerbound"}
    for tokens in _scan_token_streams(_owner_tokens(text)):
        for start in range(len(tokens)):
            joined_token = ""
            for end in range(start, len(tokens)):
                joined_token += tokens[end]
                if len(joined_token) > 24:
                    break
                if joined_token in phrases or \
                        RESTRICTION_WORDS.fullmatch(joined_token):
                    return True
    # Per position beside the fixed streams: 6lockin6, b1ack11st
    # and f11terin6 spell listed words with one digit read one
    # way early and another late, and 9uota spells quota with 9
    # read as q, so joined shapes judge each digit position
    # either way inside the same cap.
    return _ambiguous_joined_hit(
        _owner_tokens(text), 24, _RESTRICTION_TRIE)


def check_plan(pack, plan, now=None,
               max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
               expected_pack_sha256=None):
    """Diff a continuation plan against the pack. Drift fails by name.

    Coordinator binding is mandatory and has one shape: the
    expected pack hash recorded outside agent-writable files at
    build time. Without a well-shaped recorded hash the check
    refuses pack_binding_missing, because anyone can edit and
    rehash a pack. Restriction tracing proves a row was named,
    never that the row is relevant; relevance stays human review.
    Numeric-only and plain-quantity caps are S4 structural
    territory until that detector is wired; this word scan does
    not claim them.
    """
    # The raw check time goes to _check_pack first, so a junk
    # shape names malformed_input there instead of silently
    # becoming the real Nigerian time on this public path.
    findings, derived_rows = _check_pack(
        pack, now=now, max_age_hours=max_age_hours,
        expected_pack_sha256=expected_pack_sha256)
    now = _coerce_now(now)
    if not isinstance(pack, dict):
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    if not isinstance(plan, dict):
        findings.append(_finding(
            "malformed_plan", "Continuation plan is not an object."))
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    if not _plain_shape_ok(plan):
        findings.append(_finding(
            "malformed_plan",
            "Continuation plan is not a bounded plain shape. "
            "Circular, set, bytes, mixed key, deeply nested, "
            "oversize string or non-finite values refuse by name."))
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    source_rows = derived_rows
    if source_rows is None:
        source_rows = _safe_rows(pack)
    rows_by_id = {}
    for row in source_rows:
        rows_by_id.setdefault(row["id"], row)
    known_ids = set(rows_by_id)
    if plan.get("basis") != "registry":
        findings.append(_finding(
            "summary_basis",
            "Plan basis is %s, not the registry. A summary is an "
            "interpretation and cannot authorise continuation."
            % _echo(plan.get("basis"))))
    cited_raw = plan.get("cited_row_ids") or []
    if isinstance(cited_raw, list) and len(cited_raw) > MAX_ROWS:
        findings.append(_finding(
            "malformed_plan",
            "Plan cited_row_ids is over the %s count bound."
            % MAX_ROWS))
        cited_raw = []
    if not isinstance(cited_raw, list) or not all(
            isinstance(r, str) for r in cited_raw):
        findings.append(_finding(
            "malformed_plan",
            "Plan cited_row_ids is not a list of row id strings."))
        cited_raw = [r for r in cited_raw if isinstance(r, str)] \
            if isinstance(cited_raw, list) else []
    cited = set(cited_raw)
    for row_id in sorted(cited - known_ids):
        findings.append(_finding(
            "unknown_row",
            "Plan cites row %s, which is not in the registry pack."
            % _echo(row_id), row_id))
    deferred = {}
    deferred_raw = plan.get("deferred_rows") or []
    if isinstance(deferred_raw, list) \
            and len(deferred_raw) > MAX_ROWS:
        findings.append(_finding(
            "malformed_plan",
            "Plan deferred_rows is over the %s count bound."
            % MAX_ROWS))
        deferred_raw = []
    if not isinstance(deferred_raw, list):
        findings.append(_finding(
            "malformed_plan", "Plan deferred_rows is not a list."))
        deferred_raw = []
    for entry in deferred_raw:
        if not isinstance(entry, dict):
            findings.append(_finding(
                "malformed_plan",
                "Deferred row entry %s is not an object naming "
                "row_id, owner, reason and review point."
                % _echo(entry)))
            continue
        row_id = entry.get("row_id")
        if not isinstance(row_id, str) or not row_id:
            findings.append(_finding(
                "malformed_plan",
                "Deferred row entry row_id %s is not a row id "
                "string." % _echo(row_id)))
            continue
        if row_id not in known_ids:
            findings.append(_finding(
                "unknown_row",
                "Plan defers row %s, which is not in the registry pack."
                % _echo(row_id), row_id))
            continue
        problems = _deferral_problems(
            pack, entry, rows_by_id[row_id])
        if problems:
            findings.append(_finding(
                "deferral_incomplete",
                "Row %s deferral is incomplete: %s. A silent or "
                "placeholder deferral is a dropped directive."
                % (_echo(row_id), "; ".join(problems)), row_id))
        else:
            deferred[row_id] = entry
    if derived_rows is not None:
        required = {r["id"] for r in derived_rows
                    if r.get("status") != "proven"}
    else:
        required = _required_ids(pack)
    for row_id in sorted(required):
        if row_id not in cited and row_id not in deferred:
            findings.append(_finding(
                "missing_row",
                "Row %s is violated, unproven or unknown-status and "
                "the plan neither cites it nor defers it to a "
                "recorded owner. The plan drifted from the registry."
                % _echo(row_id), row_id))
    if required and not (required & cited) and required <= set(deferred):
        countersign = plan.get("deferral_countersign")
        coordinators = _str_set(
            pack.get("recorded_coordinators") or []) or set()
        problems = []
        if not isinstance(countersign, dict):
            problems.append("no countersign object")
            countersign = {}
        if not _answerable_owner(countersign.get("by")) or \
                countersign.get("by") not in coordinators:
            problems.append(
                "countersign identity %s is not a recorded "
                "coordinator identity"
                % _echo(countersign.get("by")))
        signed_at = _parse_wat(countersign.get("at_wat"))
        if signed_at is None:
            problems.append("countersign carries no readable "
                            "Nigerian time")
        elif signed_at > now + timedelta(minutes=5):
            problems.append("countersign time is in the future")
        generated = _parse_wat(pack.get("generated_at_wat"))
        if signed_at is not None and generated is not None \
                and signed_at < generated:
            problems.append("countersign time is before the pack "
                            "was generated")
        if problems:
            findings.append(_finding(
                "deferral_countersign_missing",
                "Every required row is deferred and none is cited. "
                "That shape needs a recorded coordinator countersign: "
                "%s. Or the plan cites and works a row instead of "
                "parking the whole registry." % "; ".join(problems)))
    items_raw = plan.get("items") or []
    if isinstance(items_raw, list) and len(items_raw) > MAX_ITEMS:
        findings.append(_finding(
            "malformed_plan",
            "Plan items is over the %s count bound." % MAX_ITEMS))
        items_raw = []
    if not isinstance(items_raw, list):
        findings.append(_finding(
            "malformed_plan", "Plan items is not a list."))
        items_raw = []
    for item in items_raw:
        if not isinstance(item, dict):
            findings.append(_finding(
                "malformed_plan",
                "Plan item %s is not an object." % _echo(item)))
            continue
        registry_id = item.get("registry_id")
        text = " ".join(_item_strings(item))
        if registry_id is not None and not isinstance(registry_id, str):
            findings.append(_finding(
                "malformed_plan",
                "Plan item registry_id %s is not a row id string."
                % _echo(registry_id)))
        elif registry_id and registry_id not in known_ids:
            findings.append(_finding(
                "unknown_row",
                "Plan item traces to row %s, which is not in the "
                "registry pack: %s"
                % (_echo(registry_id), _echo(text)), registry_id))
        elif not registry_id and (
                item.get("kind") == "rule"
                or _restriction_hit(text)):
            # Invented rules arrive as task steps and title fields,
            # not only as rules. Every string value is scanned. The
            # escape is tracing the item to a registry row, never a
            # waiver flag: a waiver field is ignored by design.
            # Tracing proves a row was named, not that it is
            # relevant; relevance stays human review.
            findings.append(_finding(
                "orphan_rule",
                "Plan states a restriction with no registry row "
                "behind it: %s An untraced restriction is an "
                "invented rule until the owner approves it by name. "
                "Trace it to a registry row to pass; there is no "
                "waiver." % _echo(text)))
    findings.extend(_check_artefacts(
        pack, plan.get("artefact_fields_checked"),
        hash_files=_binding_ok(pack, expected_pack_sha256)))
    return {"ok": not findings, "findings": findings,
            "checked_at_wat": _now_wat()}


def make_acknowledgement(pack, agent):
    """The record an agent writes after rereading the pack. The
    agent identity runs the plain shape guard, so a lone surrogate
    identity refuses here instead of only refusing at verify time,
    when the acknowledgement is already written."""
    if not isinstance(pack, dict):
        raise ValueError(
            "malformed_pack acknowledgement needs a pack object")
    if not isinstance(agent, str) or not agent.strip() \
            or not _plain_shape_ok(agent):
        raise ValueError(
            "malformed_plan acknowledgement needs an agent identity")
    if not _plain_shape_ok(pack):
        raise ValueError(
            "malformed_pack pack is not a bounded plain shape")
    artefacts = pack.get("artefacts") or []
    if not isinstance(artefacts, list) \
            or len(artefacts) > MAX_ARTEFACTS or not all(
            isinstance(a, dict) and isinstance(a.get("path"), str)
            for a in artefacts):
        raise ValueError(
            "malformed_pack pack artefacts are not path records")
    rows = pack.get("registry_rows") or []
    if not isinstance(rows, list) or len(rows) > MAX_ROWS or not all(
            isinstance(r, dict) and isinstance(r.get("id"), str)
            for r in rows):
        raise ValueError(
            "malformed_pack pack registry rows carry no usable id")
    matrix = pack.get("matrix") if isinstance(pack.get("matrix"), dict) \
        else {}
    return {
        "schema": "context-rehydration-ack-v1",
        "agent": agent,
        "acknowledged_at_wat": _now_wat(),
        "pack_generated_at_wat": pack.get("generated_at_wat"),
        "matrix_sha256": matrix.get("sha256"),
        "row_ids_read": [r["id"] for r in rows],
        "required_row_ids": sorted(_required_ids(pack)),
        "artefact_fields_checked": [
            {"path": a["path"], "sha256": a.get("sha256")}
            for a in artefacts],
        "heads": pack.get("heads", {}),
        "generation_state": pack.get("generation_state", {}),
        "summary_authoritative": False,
    }



def verify_acknowledgement(pack, ack, now=None,
                           max_age_hours=DEFAULT_MAX_PACK_AGE_HOURS,
                           expected_pack_sha256=None,
                           expected_agent=None):
    """Verify the acknowledgement against the pack, field by field.

    Coordinator binding is mandatory, the one recorded pack hash
    shape as check_plan, and expected_agent is required: the
    dispatched lane identity.
    Limit, stated plainly: an acknowledgement proves the agent
    copied the pack fields, not that it read or understood the rows.
    The drift check on the continuation plan is the real control.
    """
    # Raw check time first, as in check_plan, so junk names
    # malformed_input instead of silently becoming real time.
    findings, derived_rows = _check_pack(
        pack, now=now, max_age_hours=max_age_hours,
        expected_pack_sha256=expected_pack_sha256)
    now = _coerce_now(now)
    if not isinstance(pack, dict):
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    if not isinstance(ack, dict) or not _plain_shape_ok(ack):
        findings.append(_finding(
            "malformed_plan",
            "Acknowledgement is not a bounded plain object."))
        return {"ok": False, "findings": findings,
                "checked_at_wat": _now_wat()}
    if ack.get("summary_authoritative") is not False:
        findings.append(_finding(
            "summary_basis",
            "Acknowledgement does not mark the summary "
            "non-authoritative."))
    pack_matrix = pack.get("matrix") \
        if isinstance(pack.get("matrix"), dict) else {}
    if ack.get("matrix_sha256") != pack_matrix.get("sha256"):
        findings.append(_finding(
            "artefact_stale",
            "Acknowledgement read a different matrix than the pack."))
    if derived_rows is not None:
        required = {r["id"] for r in derived_rows
                    if r.get("status") != "proven"}
    else:
        required = _required_ids(pack)
    read_raw = ack.get("row_ids_read") or []
    if isinstance(read_raw, list) and len(read_raw) > MAX_ROWS:
        findings.append(_finding(
            "malformed_plan",
            "Acknowledgement row_ids_read is over the %s count "
            "bound." % MAX_ROWS))
        read_raw = []
    if not isinstance(read_raw, list):
        findings.append(_finding(
            "malformed_plan",
            "Acknowledgement row_ids_read is not a list."))
        read_raw = []
    read = {r for r in read_raw if isinstance(r, str)}
    for row_id in sorted(required):
        if row_id not in read:
            findings.append(_finding(
                "missing_row",
                "Acknowledgement never read required row %s."
                % _echo(row_id),
                row_id))
    if not isinstance(expected_agent, str) or not expected_agent.strip():
        findings.append(_finding(
            "ack_incomplete",
            "No expected_agent supplied. Verify-ack requires the "
            "dispatched lane identity; any name alone is shape only."))
    if not ack.get("agent"):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement names no agent. An unsigned record "
            "binds nobody."))
    elif expected_agent and ack.get("agent") != expected_agent:
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement agent %s is not the dispatched lane "
            "identity %s."
            % (_echo(ack.get("agent")), _echo(expected_agent))))
    if ack.get("pack_generated_at_wat") != pack.get("generated_at_wat"):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement pack time does not match the pack. It "
            "acknowledges a different pack."))
    if ack.get("heads") != pack.get("heads", {}):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement heads do not match the pack heads."))
    if ack.get("generation_state") != pack.get("generation_state", {}):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement generation state does not match the "
            "pack generation state."))
    acked = _parse_wat(ack.get("acknowledged_at_wat"))
    generated = _parse_wat(pack.get("generated_at_wat"))
    if acked is None:
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement carries no readable Nigerian time "
            "stamp."))
    elif acked > now + timedelta(minutes=5):
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement time is in the future. Nobody "
            "acknowledges a pack tomorrow."))
    elif generated is not None and acked < generated:
        findings.append(_finding(
            "ack_incomplete",
            "Acknowledgement time is before the pack was generated. "
            "Nobody reads a pack before it exists."))
    findings.extend(_check_artefacts(
        pack, ack.get("artefact_fields_checked"),
        hash_files=_binding_ok(pack, expected_pack_sha256)))
    return {"ok": not findings, "findings": findings,
            "checked_at_wat": _now_wat()}


def _add_binding_args(cmd):
    """The one coordinator binding argument. The expected pack hash
    was recorded outside agent-writable files at build time. There
    is no independent-set alternative: that shape never bound pack
    generation time, registry identity or artefact hashes, so the
    lane 320 repair removed it. Old independent flags are now
    unrecognized arguments and fail at the command line."""
    cmd.add_argument("--expected-pack-sha256",
                     help="pack hash recorded outside "
                          "agent-writable files at build time, "
                          "64 lowercase hex characters")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    pack_cmd = sub.add_parser("pack", help="build a rehydration pack")
    pack_cmd.add_argument("--matrix", required=True)
    pack_cmd.add_argument("--registry")
    pack_cmd.add_argument("--artefact", action="append", default=[])
    pack_cmd.add_argument("--head", action="append", default=[],
                          help="name=hash, repeatable")
    pack_cmd.add_argument("--generation-json", default="{}")
    pack_cmd.add_argument("--summary-file")
    pack_cmd.add_argument("--recorded-owner", action="append",
                          default=[],
                          help="coordinator-recorded deferral owner")
    pack_cmd.add_argument("--recorded-coordinator", action="append",
                          default=[],
                          help="coordinator identity allowed to "
                               "countersign a defer-all plan")
    pack_cmd.add_argument("--out", required=True)
    check_cmd = sub.add_parser("check", help="drift-check a plan")
    check_cmd.add_argument("--pack", required=True)
    check_cmd.add_argument("--plan", required=True)
    check_cmd.add_argument("--max-age-hours", type=float,
                           default=DEFAULT_MAX_PACK_AGE_HOURS)
    _add_binding_args(check_cmd)
    ack_cmd = sub.add_parser("ack", help="write an acknowledgement")
    ack_cmd.add_argument("--pack", required=True)
    ack_cmd.add_argument("--agent", required=True)
    ack_cmd.add_argument("--out", required=True)
    verify_cmd = sub.add_parser("verify-ack")
    verify_cmd.add_argument("--pack", required=True)
    verify_cmd.add_argument("--ack", required=True)
    verify_cmd.add_argument("--max-age-hours", type=float,
                            default=DEFAULT_MAX_PACK_AGE_HOURS)
    _add_binding_args(verify_cmd)
    verify_cmd.add_argument("--expected-agent", required=True,
                            help="dispatched lane identity, required")
    args = parser.parse_args(argv)

    try:
        return _run(args)
    except (OSError, ValueError, TypeError, AttributeError,
            KeyError, RecursionError) as exc:
        print(json.dumps({"ok": False, "findings": [
            {"code": "malformed_input",
             "message": _echo(exc, MESSAGE_CAP)}]},
            indent=2))
        return 2


def _load_json_bounded(path):
    """One bounded JSON file read for the command line, counted
    while reading a regular file. Oversize, non-regular and
    deeply nested files refuse by bound name at exit 2, never a
    traceback."""
    raw = _read_bounded(path, MAX_INPUT_BYTES)
    try:
        return json.loads(raw)
    except UnicodeDecodeError:
        raise ValueError(
            "malformed_input %s is not readable UTF-8 JSON"
            % _echo(path))
    except RecursionError:
        raise ValueError(
            "input_bound %s nests deeper than the %s depth "
            "bound" % (_echo(path), MAX_DEPTH))


def _run(args):
    if args.command == "pack":
        heads = dict(pair.split("=", 1) for pair in args.head)
        summary = ""
        if args.summary_file:
            summary = _read_bounded(
                args.summary_file, MAX_INPUT_BYTES).decode("utf-8")
        pack = build_pack(args.matrix, args.artefact, heads,
                          json.loads(args.generation_json), summary,
                          args.registry,
                          recorded_owners=args.recorded_owner,
                          recorded_coordinators=args.recorded_coordinator)
        with open(args.out, "w") as fh:
            json.dump(pack, fh, indent=2)
        print("pack written: %s rows, %s required, summary "
              "non-authoritative, pack_sha256 %s"
              % (len(pack["registry_rows"]),
                 len(pack["required_row_ids"]), pack["pack_sha256"]))
        return 0
    pack = _load_json_bounded(args.pack)
    if args.command == "ack":
        ack = make_acknowledgement(pack, args.agent)
        with open(args.out, "w") as fh:
            json.dump(ack, fh, indent=2)
        print("acknowledgement written for %s" % _echo(args.agent))
        return 0
    target = args.plan if args.command == "check" else args.ack
    payload = _load_json_bounded(target)
    checker = check_plan if args.command == "check" \
        else verify_acknowledgement
    kwargs = dict(
        max_age_hours=args.max_age_hours,
        expected_pack_sha256=args.expected_pack_sha256)
    if args.command == "verify-ack":
        kwargs["expected_agent"] = args.expected_agent
    result = checker(pack, payload, **kwargs)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
