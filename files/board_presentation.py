"""Board presentation truth layer (DS19 Slice B: Q1 Q2 Q5 Q6 Q7 Q10
Q14 Q15 Q16, approved 19 Dec 2026).

Pure helpers, no I/O, no booking, no delivery. build_report.py and
board_honesty.py render from these so labels, EV wording, odds age,
started handling, No bet reasons, interim confidence wording, counts,
coverage tier and story conflicts cannot drift between surfaces.

Defensive by design: every field is read with .get and missing data
renders as missing, never invented. If Slice D lands a versioned
config or gates module, the constants below (buffer minutes, odds-age
reprice line, thin cap) are the integration points to re-point at it.
"""
from __future__ import annotations

import array
import collections
import collections.abc
import decimal
import fractions
import math
import claimed_probability
import re
import unicodedata
import weakref
from datetime import datetime, timedelta, timezone


_TEXT_NODE_BOUND = 10000


def _is_text_container(value):
    """Container shapes whose text reading expands
    children, lane 5915: mappings, sequences, sets,
    dict views and other iterables print their items,
    so each is judged by the bounded walk before str
    or repr allocates it whole. String and bytes
    shapes are leaves, never containers here."""
    return isinstance(value, (
        collections.abc.Mapping, list, tuple, set,
        frozenset, collections.deque, collections.UserList,
        collections.abc.MappingView)) or (
            isinstance(value, collections.abc.Iterable)
            and not isinstance(value, (
                str, bytes, bytearray, memoryview,
                array.array, collections.UserString)))


def _numeric_leaf_width(item):
    """Printed width estimate for a numeric leaf, or
    None, lane 5915: repr prints every digit, so a
    flood of wide integers, floats, fractions or
    decimals amplifies past the leaf budget exactly
    as a flood of long strings does. Width is judged
    from bit length and digit counts, never by
    formatting the value first."""
    if isinstance(item, bool) or item is None:
        return 5
    if isinstance(item, int):
        return item.bit_length() // 3 + 2
    if isinstance(item, float):
        return 24
    if isinstance(item, complex):
        return 48
    if isinstance(item, fractions.Fraction):
        return (item.numerator.bit_length() // 3
                + item.denominator.bit_length() // 3 + 12)
    if isinstance(item, decimal.Decimal):
        sign, digits, exponent = item.as_tuple()
        return min(_TEXT_NODE_BOUND + 1,
                   len(digits) + abs(exponent) + 8)
    return None


def _container_text_bounded(value):
    """Total container size reading, lane 5879 and
    lane 5888: width nested one level down defeats an
    outer width guard, and many leaves just under the
    single leaf bound defeat a node count, so total
    nodes and total leaf text are judged iteratively
    before str or repr allocates the container whole.
    Width is judged against the remaining node budget
    before children are pushed, a shared reference
    counts at every expansion because repr expands it
    too, and string and bytes leaves draw down one
    shared leaf text budget, so a nested wide, cyclic,
    shared or aggregate leaf flood reads as past the
    bound without allocating its repr. Bytearray and
    memoryview leaves draw the same budget, lane 5900,
    a memoryview by its byte count, so those leaf
    types cannot print whole past the bound either.
    Array leaves and deque containers draw the same
    budget, lane 5908, an array by its byte count and
    element count, and a released memoryview reads as
    past the bound instead of raising. Numeric leaves
    draw the budget by printed width and mapping,
    dict view, UserList, UserDict, ChainMap,
    UserString and other iterable leaves walk the
    same bound, lane 5915, so those shapes cannot
    print whole past the bound either."""
    budget = _TEXT_NODE_BOUND
    leaf_budget = _TEXT_NODE_BOUND
    stack = [value]
    while stack:
        item = stack.pop()
        budget -= 1
        if budget < 0:
            return False
        if isinstance(item, (str, bytes, bytearray,
                             collections.UserString)):
            leaf_budget -= len(item)
            if leaf_budget < 0:
                return False
            continue
        if isinstance(item, memoryview):
            try:
                leaf_budget -= item.nbytes
            except ValueError:
                # Released view, lane 5908: the byte
                # count itself raises, so the leaf reads
                # as past the bound, never raises.
                return False
            if leaf_budget < 0:
                return False
            continue
        if isinstance(item, array.array):
            # Array leaf, lane 5908 and lane 5915: repr
            # prints every element, so byte count alone
            # understates wide numeric elements and
            # element count alone understates nothing,
            # judge both beside a wide element width.
            leaf_budget -= max(len(item) * item.itemsize,
                               len(item) * 24)
            if leaf_budget < 0:
                return False
            continue
        width = _numeric_leaf_width(item)
        if width is not None:
            leaf_budget -= width
            if leaf_budget < 0:
                return False
            continue
        if isinstance(item, collections.abc.Mapping):
            if 2 * len(item) > budget:
                return False
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, (list, tuple, set, frozenset,
                              collections.deque,
                              collections.UserList,
                              collections.abc.MappingView)):
            if len(item) > budget:
                return False
            stack.extend(item)
        elif isinstance(item, collections.abc.Iterable):
            # Other iterable leaf, lane 5915: items are
            # read one at a time against the remaining
            # node budget, so an endless iterable reads
            # as past the bound instead of hanging, and
            # a raising iterable reads the same way.
            if isinstance(item, collections.abc.Sized) \
                    and len(item) > budget:
                return False
            try:
                for child in item:
                    budget -= 1
                    if budget < 0:
                        return False
                    stack.append(child)
            except Exception:  # noqa: BLE001 - fail closed
                return False
        else:
            # Other leaf, lane 5915: an unknown printed
            # form draws a bounded share of the leaf
            # budget, so a flood of such leaves cannot
            # print whole past the bound either.
            leaf_budget -= 128
            if leaf_budget < 0:
                return False
    return True

def _text(value, cap=None):
    """Safe text reading, lane 5841, lane 5861, lane
    5870, lane 5879 and lane 5888: a huge integer, or
    a container holding one, refuses text conversion
    past the digit limit, a container nested deep
    enough refuses conversion by recursion, and a
    container past the total node or total leaf text
    bound would allocate its whole repr before any
    cap could judge it, so each reads as no text,
    never raises. A lone surrogate reads
    as the replacement character, so printed text
    stays encodable on the next utf-8 write. Honest
    values read exactly as str() read them, capped
    only where the caller names a bound, and the cap
    slices before encoding so an oversized string is
    never encoded whole. Mapping, view, iterable,
    bytes and UserString shapes read through the
    same bound, lane 5915, and a container reading
    past the bound in printed form reads as no text
    instead of printing whole."""
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    elif _is_text_container(value) \
            and not _container_text_bounded(value):
        return ""
    elif isinstance(value, (bytes, bytearray, memoryview,
                            array.array,
                            collections.UserString)) \
            and not _container_text_bounded([value]):
        # Oversized bytes, bytearray, memoryview, array
        # or UserString leaf, lane 5900, lane 5908 and
        # lane 5915: its repr would allocate whole
        # before any cap, so it reads as no text like
        # a container past the leaf bound.
        return ""
    else:
        try:
            text = str(value)
        except (TypeError, ValueError, OverflowError,
                RecursionError):
            return ""
        if _is_text_container(value) \
                and len(text) > _TEXT_NODE_BOUND:
            return ""
    if cap is not None:
        text = text[:cap]
    return text.encode("utf-8", "replace").decode("utf-8")


def _safe_repr(value):
    """Problem message reading, lane 5841, lane 5870
    and lane 5879: a record holding a huge integer
    refuses repr past the digit limit and a record
    nested deep enough refuses repr by recursion, so
    each reads as not recorded, never raises. A
    container past the total node or total leaf text
    bound reads the same way before repr allocates it
    whole, and an oversized bytearray, memoryview or
    array leaf reads the same way, lane 5900 and lane
    5908. A released memoryview reads the same way
    instead of raising. Mapping, view, iterable,
    bytes and UserString shapes read through the
    same bound, lane 5915."""
    if _is_text_container(value) \
            and not _container_text_bounded(value):
        return "not recorded"
    if isinstance(value, (bytes, bytearray, memoryview,
                          array.array,
                          collections.UserString)) \
            and not _container_text_bounded([value]):
        return "not recorded"
    try:
        return _text(repr(value), _STAMP_TEXT_CAP)
    except (TypeError, ValueError, OverflowError,
            RecursionError):
        return "not recorded"

def _count(value):
    """Bounded count guard, lane 5841 and lane 5848: a
    count past a trillion, a digit string past twelve
    digits, or a superscript or circled digit string the
    conversion refuses is not a board count and reads as
    not recorded, never raises."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if abs(value) <= 10 ** 12 else None
    if isinstance(value, float):
        if math.isfinite(value) and abs(value) <= 10 ** 12:
            return int(value)
        return None
    if isinstance(value, str):
        text = value.strip()
        digits = text[1:] if text[:1] in ("+", "-") else text
        if digits.isdigit() and len(digits) <= 12:
            # Guard the conversion itself, lane 5844: a
            # superscript or circled digit passes isdigit
            # and raises ValueError in int(), so it reads
            # as not recorded, never raises. Digit strings
            # the conversion accepts keep reading as counts.
            try:
                return int(text)
            except ValueError:
                return None
    return None


_STAMP_TEXT_CAP = 512


def _stamp_scalar(value):
    """Bounded scalar stamp, lane 5848 and lane 5861: an
    honest identity or label scalar stamps exactly as
    recorded, while a huge integer, a non-finite number
    or a container reads as not recorded, and a string
    stamps through the bounded text guard, lone
    surrogates replaced and length capped, so the
    stamped surface stays serialisable and never raises
    on the next json write.
    """
    if isinstance(value, str):
        return _text(value, _STAMP_TEXT_CAP)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value if abs(value) <= 10 ** 12 else None
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return None


def _stamp_record(value):
    """Bounded record stamp, lane 5861 and lane 5870: a
    caller record stamps through one iterative bounded
    walk, identity and label scalars through
    _stamp_scalar, honest nested fields preserved
    inside depth and node bounds, container width
    judged against the remaining node budget before
    any copy or child allocation, a cycle, deep
    nesting or a width or node flood reading as not
    recorded at that leaf, so a reconciliation surface
    stays serialisable and never raises on the next
    json write. Bounded integer and float keys stamp
    as recorded, and every stamped key is unique in
    its json form inside one record: a capped, empty
    or fallback key that would collide takes a bounded
    numbered suffix instead of silently overwriting a
    field, assigned from one forward counter so
    colliding keys stay linear, lane 5879. A shared
    reference stamps once through the memo."""
    holder = {}
    memo = {}
    ancestors = set()
    nodes = 0
    stack = [(False, value, 0, holder, "root")]
    while stack:
        is_exit, item, depth, parent, key = stack.pop()
        if is_exit:
            ancestors.discard(id(item))
            continue
        nodes += 1
        if nodes > 10000 or depth > 32:
            parent[key] = None
            continue
        if isinstance(item, (dict, list, tuple, set,
                             frozenset)):
            if id(item) in ancestors:
                parent[key] = None
                continue
            if id(item) in memo:
                parent[key] = memo[id(item)]
                continue
            # Breadth judged before allocation, lane
            # 5870: width past the remaining node budget
            # reads as not recorded at this leaf without
            # copying the container or pushing a stack
            # entry per child.
            if len(item) > 10000 - nodes:
                parent[key] = None
                continue
            copied = {} if isinstance(item, dict) else \
                [None] * len(item)
            memo[id(item)] = copied
            parent[key] = copied
            ancestors.add(id(item))
            stack.append((True, item, depth, parent, key))
            if isinstance(item, dict):
                entries = []
                used_json_keys = set()
                # Linear suffix assignment, lane 5879:
                # one forward counter per record, never
                # restarting at 2, so each skipped
                # candidate is a distinct used key and
                # colliding keys cannot rescan quadratically.
                next_suffix = 2
                for item_key, item_value in item.items():
                    stamp_key = _stamp_scalar(item_key)
                    if isinstance(stamp_key, bool):
                        json_key = "true" if stamp_key \
                            else "false"
                    elif isinstance(stamp_key, (int, float)):
                        json_key = repr(stamp_key)
                    elif isinstance(stamp_key, str) \
                            and stamp_key:
                        json_key = stamp_key
                    else:
                        stamp_key = "not_recorded"
                        json_key = stamp_key
                    if json_key in used_json_keys:
                        # Unique stamped keys, lane 5870
                        # and lane 5879: a collision takes
                        # a bounded numbered suffix from
                        # the forward counter, trimming
                        # the base to the cap, so no field
                        # is silently overwritten. A
                        # numeric key colliding with an
                        # earlier string key stamps under
                        # the suffixed string form.
                        base = json_key
                        while True:
                            tail = " #%d" % next_suffix
                            next_suffix += 1
                            candidate = base[
                                :_STAMP_TEXT_CAP - len(tail)] \
                                + tail
                            if candidate not in used_json_keys:
                                break
                        stamp_key = candidate
                        json_key = candidate
                    used_json_keys.add(json_key)
                    entries.append((stamp_key, item_value))
                for stamp_key, item_value in reversed(entries):
                    stack.append((False, item_value, depth + 1,
                                  copied, stamp_key))
            else:
                values = list(item)
                for index in range(len(values) - 1, -1, -1):
                    stack.append((False, values[index],
                                  depth + 1, copied, index))
            continue
        parent[key] = _stamp_scalar(item)
    return holder.get("root")


try:
    from market_register import display_market_name as _display_market_name
except Exception:  # noqa: BLE001 - label fallback keeps raw name
    def _display_market_name(market, specifier=""):
        return _text(market or "")


def _market_name(market, specifier=""):
    """Display name through the safe text reading, lane
    5841: a huge market or specifier value reads as no
    name, never raises inside the register helper."""
    try:
        return _text(_display_market_name(market, specifier),
                     _STAMP_TEXT_CAP)
    except Exception:  # noqa: BLE001 - raw name fallback
        return _text(market, _STAMP_TEXT_CAP)

try:
    from zoneinfo import ZoneInfo
    WAT = ZoneInfo("Africa/Lagos")
except Exception:  # pragma: no cover
    WAT = timezone(timedelta(hours=1), "WAT")

# The one shared bookable buffer definition for the slip path:
# slip rebuild cutoff, slip contract, board presentation and
# the postbooking allocation denominator all read this value,
# and the gate config threshold is tested equal to it. Thirty
# minutes matches the delivered board booker (F-324). A second
# copy is how the rebuild cutoff drifted to ten minutes while
# the booker refused legs inside thirty (23 Dec 2026).
BOOKABLE_BUFFER_MINUTES = 30
ODDS_REPRICE_MINUTES = 240         # Q5: over 4h needs live reprice
THIN_QUALITY_CAP = 40.0            # Q15: cap when core inputs missing

NO_BET_CODES = ("kicked_off", "no_odds", "gate_blocked", "audit_blocked",
                "thin_data", "market_unmodeled", "pivot_failed")

# Owner decisions D1, D2 and D4 (19 Dec 2026, FINAL plan, Slice DI
# names). D1: the Slip Score provisional label stays everywhere the
# score is shown or explained. The weights are confirmed (D9); the
# label stays because the trial record does not yet prove the
# ranking. D4: P4 is Short 5; the existing Top 5 keeps its name.
# Historical Slip Score names only. Peter retired these
# categories on 23 Dec 2026; old boards remain readable.
SLIP_SCORE_NAMES = {
    "top_3_slip_score": "Top 3 by Slip Score (provisional)",
    "top_5_slip_score": "Short 5 by Slip Score (provisional)",
    "top_8_slip_score": "Top 8 by Slip Score (provisional, step-up only)",
}
# Retired 23 Dec 2026 categories keep historical display names
# above so old boards stay readable. They are not trial slips
# and never appear in the active presentation order below.
TRIAL_SLIP_CATEGORIES = frozenset({
    "single_pick", "steady_2", "singles_basket"})
SLIP_SCORE_PROVISIONAL_LINE = (
    "Slip Score (provisional): the weights are confirmed, but the "
    "trial record does not yet prove the ranking.")
TRIAL_SLIP_LINE = (
    "Trial slip: 14 scored days, kill below -7 units, not "
    "approved permanent.")


def clean_dashes(text):
    """Generated board text carries no em dash or en dash.

    Generators call this at the output boundary, so template
    text and recorded reason text alike ship with a plain
    hyphen. None renders as empty, never invented. String
    input is a whole document transform, lane 5879:
    report builders pass the finished document through
    here, so the output is that document with dashes
    replaced, same length class, never amplified and
    never truncated. Container input past the total
    node bound reads as empty through _text, and
    printed callers cap their own short text.
    """
    if text is None:
        return ""
    return _text(text).replace("\u2014", "-").replace("\u2013", "-")


def slip_display_name(category=None, name=None):
    """Approved board name for a slip (D1/D4). An old or booked
    name never drops the provisional label, and P4 never prints
    as Top 5. Achieved-count and part suffixes are kept."""
    # Printed name capped, lane 5870: an oversized
    # recorded name never prints whole.
    cat = _text(category or "", _STAMP_TEXT_CAP) \
        .split("_part")[0]
    text = _text(name or "", _STAMP_TEXT_CAP).strip()
    part = ""
    if " \u2014 Part " in text:
        text, part = text.split(" \u2014 Part ", 1)
        part = " \u2014 Part " + part
    achieved = ""
    for suffix in (" (no qualifying legs)",):
        if text.endswith(suffix):
            text, achieved = text[:-len(suffix)], suffix
    if text.endswith(" legs)") and " (" in text:
        head, _, tail = text.rpartition(" (")
        if tail[:-6].isdigit():
            text, achieved = head, " (" + tail
    if cat == "corners_10":
        return "Corners Rush 10" + achieved + part
    if cat in SLIP_SCORE_NAMES:
        return SLIP_SCORE_NAMES[cat] + achieved + part
    if text.startswith("Top 5 by Slip Score"):
        text = "Short 5 by Slip Score" + text[len("Top 5 by Slip Score"):]
    if "Slip Score" in text and "provisional" not in text.lower():
        text = text.replace("Slip Score", "Slip Score (provisional)", 1)
    return (text + achieved + part) if text else text


def slip_label_lines(category=None, name=None, existing=""):
    """D1 explanation and D2 trial label for one slip row. A line
    already printed word for word is not repeated; a stale note
    saying the weights are unapproved never counts as the D1
    explanation."""
    cat = _text(category or "", _STAMP_TEXT_CAP) \
        .split("_part")[0]
    lines = []
    if cat in SLIP_SCORE_NAMES or "slip score" in _text(
            name or "", _STAMP_TEXT_CAP).lower():
        lines.append(SLIP_SCORE_PROVISIONAL_LINE)
    if cat in TRIAL_SLIP_CATEGORIES:
        lines.append(TRIAL_SLIP_LINE)
    return [line for line in lines if line not in _text(existing or "")]


# Reader presentation order and plain words (23 Dec 2026). Report and
# Telegram both sort and label slips through these helpers so the two
# surfaces cannot drift back into scattered internal order or jargon.
SLIP_PRESENTATION_ORDER = (
    "three_odds", "three_odds_enhanced", "steady_2", "banker_treble",
    "steady_5", "single_pick", "goal_rush", "value_picks",
    "clean_sheet", "corners_10", "halves_10", "ev_plus_six",
    "bold_10", "bold_20", "long_50", "long_100", "singles_basket",
    "xg_10", "nonsenior", "overnight", "lottery_ticket",
)
_SLIP_ORDER_INDEX = {name: i for i, name in enumerate(SLIP_PRESENTATION_ORDER)}

PRESENTATION_BANNED_TERMS = (
    "headline pool", "NOT_SUPPORTED", "prod(p_model)", "overlap cap",
    "guardrails", "pool exhausted", "band ceiling", "cap-blocked",
    "joint prod", "book test failed", "(conf ", "Conf.", "de-vigged",
    "slip-eligible clean pool", "positive gate proof",
)


def presentation_violations(text):
    """Internal terms that must not reach the main reading path."""
    haystack = _text(text or "")
    return [term for term in PRESENTATION_BANNED_TERMS if term in haystack]


def strongest_heading(count):
    """Heading count always matches the picks actually listed.

    A non-finite or huge count reads as no qualified
    picks, lane 5838 and lane 5841, never raises: the
    count reads through the bounded count guard before
    any integer conversion or formatting.
    """
    n = _count(count) or 0
    if n <= 0:
        return "Strongest picks: none qualified"
    return "Strongest %d" % n


def slip_order_key(category=None, name=None, has_code=False, is_empty=False):
    """Booked slips first in a logical ladder, then pending, then empty.

    Lottery stays last among booked slips because it is the highest
    risk ticket, not because the builder happened to emit it there.
    """
    cat = _text(category or "", _STAMP_TEXT_CAP) \
        .split("_part")[0]
    group = 0 if has_code else (2 if is_empty else 1)
    return (group, _SLIP_ORDER_INDEX.get(cat, 999),
            _text(name or "", _STAMP_TEXT_CAP).lower())


def plain_slip_heading(heading, legs=None, odds=None):
    """Name a short target slip as short before naming the target.

    A one leg Long 50 ticket at 1.31 odds must never read as if the
    fifty odds target was reached. The target stays visible for the
    record, after the plain short label.
    """
    # Suffix readings judge the recorded heading whole,
    # lane 5870, and the printed heading caps after, so
    # a long digit leg count still reads as short while
    # an oversized heading never prints whole.
    text = clean_dashes(_text(heading or "").strip())
    text = {"xG 10": "Expected Goals 10",
            "Corners 10": "Corners Rush 10",
            "NONSENIOR": "Lower Level Fixtures"}.get(text, text)
    achieved = re.search(r"\s*\(achieved\s+([0-9]+(?:\.[0-9]+)?)\s+odds\)\s*$", text)
    short = bool(achieved)
    if achieved:
        text = text[:achieved.start()].strip()
        odds = float(achieved.group(1))
    count_match = re.search(r"\s*\((\d+)\s+legs?\)\s*$", text)
    if count_match and not text.lower().startswith("goal rush"):
        # Verified Three (1 legs) and similar renamed slips are short.
        short = True
        text = text[:count_match.start()].strip()
        if legs is None:
            # Bounded count guard, lane 5841: a digit string
            # past twelve digits is not a leg count and
            # never reaches int() conversion.
            legs = _count(count_match.group(1))
    if not short:
        target = re.search(r"\b(?:Long|Bold|Steady)\s+(\d+)\+?\b", text)
        if target and isinstance(odds, (int, float)) and odds < float(target.group(1)) * 0.8:
            short = True
    text = _text(text, _STAMP_TEXT_CAP)
    if not short:
        return text
    details = []
    legs_count = _count(legs) if isinstance(legs, int) else None
    if legs_count is not None:
        details.append("%d leg%s" % (legs_count,
                                     "" if legs_count == 1 else "s"))
    # Finite odds only, lane 5838: an infinite or huge
    # price never prints as infinite odds.
    odds_num = _num(odds)
    if odds_num is not None:
        details.append("%.2f odds" % odds_num)
    suffix = " (%s)" % ", ".join(details) if details else ""
    return "Short today: %s target%s" % (text, suffix)


def plain_empty_reason(reason, category=None, name=None):
    """Translate builder empty reasons into one plain reader sentence."""
    # Printed reason capped, lane 5870: an oversized
    # recorded reason never prints whole, and the known
    # phrase readings judge the bounded head.
    text = _text(reason or "", _STAMP_TEXT_CAP).strip()
    low = text.lower()
    cat = _text(category or "", _STAMP_TEXT_CAP).lower()
    label = _text(name or "", _STAMP_TEXT_CAP).lower()
    if "xg" in low or cat == "xg_10" or label.startswith("xg"):
        count = re.search(r"(\d+\s*/\s*\d+)\s+fixtures with xg", low)
        detail = (": %s fixtures with expected goals values"
                  % count.group(1).replace(" ", "") if count else "")
        return ("No code. Expected goals data was not publicly "
                "available for enough fixtures%s." % detail)
    if "corners" in low or cat == "corners_10":
        return ("No code. No corners pick passed the value and "
                "quality checks.")
    if "non-senior" in low or "nonsenior" in low or cat == "nonsenior":
        return "No code. No lower level fixture passed the checks."
    if "overnight" in low or "early fixture" in low or cat == "overnight":
        return "No code. No early fixture qualified."
    if "plus-line" in low or "plus line" in low or cat == "plus_line_away_five":
        return "No code. No away plus line pick passed the checks."
    if "overlap cap" in low or "cannot refill" in low or "already used" in low:
        return ("No code. The same fixtures were already used in "
                "stronger slips, and no clean replacement was left.")
    if ("band unreachable" in low or "book test failed" in low
            or "no clean" in low or "target odds" in low):
        return ("No code. No clean set of legs reached the target "
                "odds without padding.")
    if "unbooked" in low:
        return "No code. This slip was not booked."
    if not text or "no eligible" in low or "no qualifying" in low:
        return "No code. No pick passed the checks for this slip."
    # Unknown recorded reasons still get scrubbed of known internal
    # phrases rather than leaking builder language to the reader.
    plain = clean_dashes(text)
    replacements = (
        ("overlap cap", "fixture reuse limit"),
        ("guardrails", "checks"),
        ("pool exhausted", "no clean legs were left"),
        ("band ceiling", "target odds limit"),
        ("cap-blocked", "skipped by the fixture reuse limit"),
        ("joint prod(p_model)", "combined estimated chance"),
        ("book test failed", "booking check failed"),
        ("qualified leg(s)", "qualifying legs"),
        ("eligible leg(s)", "eligible legs"),
        ("shipped", "used"),
    )
    for old, new in replacements:
        plain = re.sub(re.escape(old), new, plain, flags=re.IGNORECASE)
    plain = re.sub(r"^\d+\s+qualifying legs but 0 used:\s*", "", plain)
    plain = plain.strip(" -")
    if not plain:
        return "No code. No pick passed the checks for this slip."
    if not plain.lower().startswith("no code"):
        plain = "No code. " + plain[0].upper() + plain[1:]
    if not plain.endswith("."):
        plain += "."
    return plain


def plain_shortfall_line(shortfall):
    """One plain line for a booked slip that missed its target."""
    if not shortfall:
        return ""
    return ("Short of target. The clean legs available could not "
            "reach the full target without padding.")


_REASON_TEXT = {
    "kicked_off": "fixture kicked off or inside the 30 minute "
                  "booking buffer, so it is not bookable",
    "no_odds": "no odds were available to price a market",
    "gate_blocked": "the analysis pick did not pass the slip gates",
    "audit_blocked": "the audit did not support this pick",
    "thin_data": "data coverage is thin for this fixture",
    "market_unmodeled": "the available markets have no model behind "
                        "them for this fixture",
    "pivot_failed": "the story market needed a pivot and no pivot "
                    "market passed",
}


def _num(value):
    """Shared numeric reading: finite numbers only.

    A huge integer overflows the finite check itself, lane
    5838, so it reads as not recorded, never raises.
    """
    if not isinstance(value, (int, float)) \
            or isinstance(value, bool):
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def _lb_pts(lb):
    """Cautious value points for the clean band, lane 5848
    and lane 5861: lb_ev of exactly 0.0 is zero points
    inside the band, never a missing reading, so the
    guarded value tests for None instead of truthiness.
    An overflowed product clamps by sign, positive inside
    the band and negative outside, never raises."""
    if _num(lb) is None:
        return None
    pts = _num(lb * 100.0)
    if pts is not None:
        return pts
    return 1e308 if lb > 0 else -1e308


def parse_time(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(
                _text(value, _STAMP_TEXT_CAP).strip()
                .replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=WAT)


def kickoff(v):
    # Non-dict row fails closed through _row, lane 5821:
    # bookable and started read kickoff through here.
    v = _row(v)
    return parse_time(v.get("kickoff_wat") or v.get("kickoff"))


def bookable(v, booking_time):
    """Bookable only if kickoff is more than 30 minutes after
    booking time. Unknown kickoff is not bookable."""
    ko, bt = kickoff(v), parse_time(booking_time)
    if ko is None or bt is None:
        return False
    # Subtract, never add to the booking time, lane 5838:
    # a booking time at the last representable moment
    # overflowed the addition instead of failing closed.
    return ko - bt > timedelta(minutes=BOOKABLE_BUFFER_MINUTES)


def started(v, booking_time):
    ko, bt = kickoff(v), parse_time(booking_time)
    return ko is not None and bt is not None and not bookable(v, bt)


def _row(v):
    """One row normaliser for every presentation entry point,
    lane 5805, lane 5821 and lane 5835: a non-dict row reads
    as no selection and fails closed, never raises, at gate,
    reason, label, card, headline, card headline, no bet
    reason, ranking labels, kickoff, bookable, started,
    headline EV, raw edge diagnostic, leg odds age,
    coverage vector, thin tier, story conflict line,
    simulated row check and exclusion record alike. The
    same guard reads mapping arguments and mapping values
    through _mapping, and collection arguments through
    _rows, so a non-dict mapping or collection fails
    closed at every public presentation entry point.
    Unhashable identity and reason values read through
    _hashable before any dict key or set membership, and
    non-finite values read through _num, lane 5838, so
    they fail closed the same way. Huge integer values
    read through _text and _count, lane 5841, arithmetic
    results read back through _num before returning or
    printing, numeric fields read through _num before
    the clean pool probe with a probe failure reading as
    clean_pool_unavailable, identity stamps read through
    _stamp_scalar, superscript digit strings read through
    the guarded count conversion, lane 5848, the clean
    pool probe walks iteratively inside depth and node
    bounds with cycle detection and a shared reference
    memo, stamped strings cap through the bounded text
    guard, and both reconciliation surfaces stamp
    through the bounded record guard, lane 5861, so a
    huge integer, a hostile digit string, an overflowed
    result, a deep or cyclic row or a hostile identity
    string fails closed the same way."""
    return v if isinstance(v, dict) else {}


def _mapping(v):
    """Mapping argument guard, lane 5835: a non-dict mapping
    or mapping value reads as missing, never raises."""
    return v if isinstance(v, dict) else {}


def _rows(v):
    """Collection argument guard, lane 5835: only a list or
    tuple carries rows. Anything else reads as no rows."""
    return v if isinstance(v, (list, tuple)) else []


def _map_get(mapping, key):
    """Mapping lookup that fails closed, lane 5835: an
    unhashable key reads as missing, never raises."""
    try:
        return _mapping(mapping).get(key)
    except TypeError:
        return None


def _hashable(value):
    try:
        hash(value)
    except TypeError:
        return False
    return True


# Default ignorable and control characters, lane 5900
# and lane 5908: zero width and bidi format marks, the
# byte order mark, soft hyphen, variation selectors,
# blank fillers, tag characters, Mongolian vowel
# separators, shorthand and musical format characters,
# specials and ascii and C1 control characters carry
# no printed meaning in a label, so a known label
# padded or split by them must read as that label,
# never evade a fence.
_INVISIBLE_LABEL_CHARS = (
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5"
    "\u180b\u180c\u180d\u180e\u180f"
    "\u200b\u200c\u200d\u200e\u200f"
    "\u202a\u202b\u202c\u202d\u202e\u2060\u2061"
    "\u2062\u2063\u2064\u2066\u2067\u2068\u2069"
    "\u206a\u206b\u206c\u206d\u206e\u206f"
    "\u2800\u3164\ufe00\ufe01\ufe02\ufe03\ufe04"
    "\ufe05\ufe06\ufe07\ufe08\ufe09\ufe0a\ufe0b"
    "\ufe0c\ufe0d\ufe0e\ufe0f\ufeff\uffa0"
    "\ufff0\ufff1\ufff2\ufff3\ufff4\ufff5\ufff6\ufff7"
    "\ufff8\ufff9\ufffa\ufffb")
_INVISIBLE_LABEL_TABLE = {
    ord(ch): None for ch in _INVISIBLE_LABEL_CHARS}
for _lo, _hi in ((0x00, 0x20), (0x7F, 0xA0),
                 (0x1BCA0, 0x1BCA4), (0x1D173, 0x1D183),
                 (0xE0001, 0xE0002), (0xE0020, 0xE0080),
                 (0xE0100, 0xE01F0)):
    _INVISIBLE_LABEL_TABLE.update(
        {code: None for code in range(_lo, _hi)})
del _lo, _hi


def _strip_invisible_label(text):
    """Label text with default ignorable and control
    characters removed, lane 5900 and lane 5908, so
    invisible padding inside or around a known label
    cannot evade the fence or ranking reading the
    plain label triggers."""
    return text.translate(_INVISIBLE_LABEL_TABLE)


# Separator runs between label words, lane 5908 and
# lane 5915: any non letter run between label words
# reads as one underscore, so a plus, colon, pipe,
# bracket wrapped or private use split known label
# reads as the underscore label, never evades by
# spelling. Homoglyph letters fold to the latin
# letter they copy, lane 5915, so a Cyrillic or
# Greek spelling reads as that label too.
_LABEL_SEPARATORS = re.compile(r"[^A-Za-z]+")
_PLAIN_LABEL = re.compile(r"[a-z0-9]+(_[a-z0-9]+)*")
_HOMOGLYPH_LABEL_TABLE = {
    ord(src): dst for src, dst in (
        ("а", "a"), ("е", "e"), ("о", "o"), ("р", "p"),
        ("с", "c"), ("у", "y"), ("х", "x"), ("і", "i"),
        ("ј", "j"), ("ѕ", "s"), ("һ", "h"), ("ԁ", "d"),
        ("А", "A"), ("В", "B"), ("Е", "E"), ("К", "K"),
        ("М", "M"), ("Н", "H"), ("О", "O"), ("Р", "P"),
        ("С", "C"), ("Т", "T"), ("Х", "X"), ("І", "I"),
        ("Ј", "J"), ("Ѕ", "S"),
        ("α", "a"), ("ε", "e"), ("ι", "i"), ("κ", "k"),
        ("μ", "u"), ("ν", "v"), ("ο", "o"), ("ρ", "p"),
        ("τ", "t"), ("υ", "u"), ("χ", "x"), ("ω", "w"),
        ("Α", "A"), ("Β", "B"), ("Ε", "E"), ("Η", "H"),
        ("Ι", "I"), ("Κ", "K"), ("Μ", "M"), ("Ν", "N"),
        ("Ο", "O"), ("Ρ", "P"), ("Τ", "T"), ("Χ", "X"),
        ("Ζ", "Z"))}
_KNOWN_LABEL_INITIALS = {}
_KNOWN_AUDIT_LABELS = frozenset({
    "SUPPORTED", "WEAKLY_SUPPORTED", "NOT_SUPPORTED",
    "UNVERIFIABLE"})


_COMBINING_LABEL_MARKS = re.compile(
    r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff"
    r"\u20d0-\u20ff\ufe20-\ufe2f]+")
_NON_ASCII_LABEL = re.compile(r"[^\x00-\x7f]+")


def _fold_label_text(text):
    """Label text folded to ascii letters, lane 5915:
    fullwidth and accented letters fold to their
    ascii base, combining marks drop, homoglyph
    letters fold to the latin letter they copy, and
    every other non ascii character reads as one
    underscore separator, so an en dash, private use
    or foreign letter split known label reads as
    that label instead of joining into one word."""
    folded = unicodedata.normalize("NFKC", text)
    folded = _strip_invisible_label(folded)
    folded = folded.translate(_HOMOGLYPH_LABEL_TABLE)
    folded = unicodedata.normalize("NFKD", folded)
    folded = _COMBINING_LABEL_MARKS.sub("", folded)
    return _NON_ASCII_LABEL.sub("_", folded)


_NON_ASCII_LETTER = re.compile(
    r"(?![\x00-\x7f])[^\W\d_]")
_SKELETON_SEPARATORS = re.compile(r"[^A-Za-z\x00]+")


def _confusable_known_label(text, known):
    """Known label a confusable string spelling
    stands for, or None, lane 5923: a recorded
    string label is a real JSON shape, so a non
    ascii letter that folding cannot read as an
    ascii letter, an Armenian or Cherokee
    lookalike beside the Cyrillic and Greek
    spellings the table folds, stands as a
    wildcard against the known label skeletons
    instead of enumerating every confusable
    letter. The strongest known label wins when
    a skeleton could stand for more than one.
    Honest unknown labels whose ascii letters
    differ from every known label keep their
    recorded reading, because the wildcard only
    ever fills a letter position the ascii
    letters already frame."""
    skeleton = unicodedata.normalize("NFKC", text)
    skeleton = _strip_invisible_label(skeleton)
    skeleton = skeleton.translate(
        _HOMOGLYPH_LABEL_TABLE)
    skeleton = unicodedata.normalize("NFKD", skeleton)
    skeleton = _COMBINING_LABEL_MARKS.sub("", skeleton)
    skeleton = _NON_ASCII_LETTER.sub("\x00", skeleton)
    skeleton = _NON_ASCII_LABEL.sub("_", skeleton)
    skeleton = _SKELETON_SEPARATORS.sub(
        "_", skeleton).strip("_").lower()
    if "\x00" not in skeleton:
        return None
    if "NOT_SUPPORTED" in known:
        order = ("NOT_SUPPORTED", "UNVERIFIABLE",
                 "WEAKLY_SUPPORTED", "SUPPORTED")
    elif "evidence_audit_stale" in known:
        order = ("evidence_audit_stale",
                 "raw_edge_quarantine",
                 "below_confidence_floor",
                 "raw_edge_nonpositive",
                 "negative_value_edge", "negative_ev",
                 "story_unaligned",
                 "audit_weakly_supported",
                 "data_thin", "thin_data",
                 "story_aligned")
    else:
        order = tuple(sorted(known))
    for label in order:
        if label not in known:
            continue
        folded = label.lower()
        if len(folded) != len(skeleton):
            continue
        if all(mark == "\x00" or mark == letter
               for mark, letter in zip(skeleton, folded)):
            return label
    return None


def _plain_label_cannot_canonicalise(text, known):
    """Plain label fast reading, lane 5908 and lane
    5915: a plain lower case ascii label that is not
    known folds only to itself, unless a digit run
    inside it could read as a separator and join the
    letter pieces into a known label, judged by the
    first letter beside the known label initials so
    a million junk labels stay cheap to scan."""
    if text in known:
        return False
    if not _PLAIN_LABEL.fullmatch(text):
        return False
    initials = _KNOWN_LABEL_INITIALS.get(known)
    if initials is None:
        initials = frozenset(
            label[0].upper() for label in known)
        _KNOWN_LABEL_INITIALS[known] = initials
    if text[0].isdigit() or text[0].upper() in initials:
        return not any(ch.isdigit() for ch in text)
    return True


def _canonical_label(text, known):
    """Canonical known label for recorded text, or
    None, lane 5908 and lane 5915: invisible and
    control characters stripped, fullwidth and
    homoglyph letters folded, combining marks
    dropped, case normalised and any non letter run
    read as one underscore before the comparison, so
    every spelling of a known label reads as that
    label. Only a known result canonicalises, honest
    unknown labels keep their recorded reading. A
    huge label reads in bounded time: past the
    length bound only a value that is a known label
    plus ignorable, combining or separator padding
    can match, judged by folding passes in C and a
    core length guard. A confusable string spelling
    whose non ascii letters the table does not fold
    reads through the skeleton wildcard, lane 5923,
    so an Armenian or Cherokee lookalike spelling
    of a known label reads as that label."""
    if text in known:
        return text
    original = text
    if len(text) > 1024:
        # Huge label, lane 5908 and lane 5915: folding
        # megabytes per label in Python made a flood
        # of huge unknown labels slow. A known label
        # is short, so fold with C passes, read every
        # non letter run as one underscore and judge
        # what is left, still exact for a padded
        # known label however the padding is spelled.
        core = text if text.isascii() else \
            _fold_label_text(text)
        core = _strip_invisible_label(core)
        core = _LABEL_SEPARATORS.sub("_", core).strip("_")
        if len(core) > 1024:
            if original.isascii():
                return None
            return _confusable_known_label(
                original, known)
        text = core
    if text.isascii():
        if _plain_label_cannot_canonicalise(text, known):
            # A huge confusable string folds to a
            # plain core here, lane 5923, so the fast
            # path miss still judges the original
            # spelling before reading as unknown.
            if original.isascii():
                return None
            return _confusable_known_label(
                original, known)
        cleaned = _LABEL_SEPARATORS.sub(
            "_", _strip_invisible_label(text)).strip("_")
        for candidate in (cleaned, cleaned.lower(),
                          cleaned.upper()):
            if candidate in known:
                return candidate
        if original.isascii():
            return None
        return _confusable_known_label(
            original, known)
    cleaned = _LABEL_SEPARATORS.sub(
        "_", _fold_label_text(text)).strip("_")
    for candidate in (cleaned, cleaned.lower(),
                      cleaned.upper()):
        if candidate in known:
            return candidate
    # Confusable string spelling, lane 5923: the
    # exact fold missed, so a non ascii letter the
    # table does not fold may still stand for a
    # known label letter. Judge the original text,
    # because the huge label core above has already
    # folded that letter to a separator.
    return _confusable_known_label(original, known)


# Every label a consumer of _labels judges by name:
# the stale fence, the ranking labels, the story
# labels and the headline blocking labels. A known
# label is read wherever it sits in the recorded
# list, lane 5900, so padding the list cannot hide
# it past a scan bound.
_KNOWN_GATE_LABELS = frozenset({
    "evidence_audit_stale", "negative_ev",
    "negative_value_edge", "story_unaligned",
    "audit_weakly_supported", "data_thin",
    "thin_data", "story_aligned",
    "raw_edge_quarantine", "below_confidence_floor",
    "raw_edge_nonpositive"})


def _known_gate_label(text):
    """Canonical known gate label for recorded text,
    or None, lane 5900, lane 5908 and lane 5915:
    invisible and control padding stripped, case,
    separators and homoglyph spellings normalised
    before the comparison, so Evidence_Audit_Stale,
    a zero width split stale label, a colon split
    stale label and a Cyrillic stale label fence
    exactly as the plain label."""
    return _canonical_label(text, _KNOWN_GATE_LABELS)


def _label_text(value):
    """Recorded label item as text, or None, lane 5908
    and lane 5915: a bytes, bytearray, memoryview or
    byte array label decodes as utf-8 with
    replacement, a released view reads as no label,
    and any other item reads through the bounded
    text guard."""
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "replace")
    if isinstance(value, memoryview):
        try:
            return value.tobytes().decode(
                "utf-8", "replace")
        except ValueError:
            return None
    if isinstance(value, array.array) \
            and value.typecode in ("b", "B"):
        return value.tobytes().decode("utf-8", "replace")
    return _text(value, _STAMP_TEXT_CAP)


# Iterator label sources, lane 5915: a generator
# label or verdict is consumed by the first reading,
# so a second reading of the same row shipped what
# the first reading fenced, and an endless generator
# hung a whole list read. An iterator source is
# materialised once with a bounded read and cached
# by identity, items read before an exception are
# kept, and a consumed source evicted from the
# bounded cache fails closed by tombstone instead
# of reading as empty.
# Named limits, coordinator ruling 28 December
# 2026, lane 5923: blockers cap at shapes a real
# recorded board, dashboard payload or report can
# carry, JSON serialisable strings, numbers, bool,
# null, arrays and plain objects. An iterator or
# custom iterable source past the materialisation
# bound below is read to the bound only, a stateful
# custom iterable is read fresh on each reading,
# and a consumed iterator that cannot be weak
# referenced loses its tombstone on cache eviction.
# None of those shapes can ride a recorded JSON
# payload, so they stand as named limits here and
# are not expanded further.
_LABEL_SOURCE_BOUND = 100000
_LABEL_ITERATOR_CACHE = {}
_LABEL_ITERATOR_CONSUMED = set()


def _materialise_iterator(source):
    """Bounded items of an iterator source, read once
    and cached, lane 5915. Returns the items and a
    fail closed flag set only when a consumed source
    was evicted from the cache, so its fence label
    can no longer be proved either way. A source
    past the bound is read to the bound only, a
    named limit under the lane 5923 ruling, because
    an iterator cannot ride a recorded JSON
    payload."""
    key = id(source)
    entry = _LABEL_ITERATOR_CACHE.get(key)
    if entry is not None and entry[0] is source:
        return entry[1], False
    if key in _LABEL_ITERATOR_CONSUMED:
        return (), True
    items = []
    try:
        for item in source:
            if len(items) >= _LABEL_SOURCE_BOUND:
                break
            items.append(item)
    except Exception:  # noqa: BLE001 - keep items read
        pass
    items = tuple(items)
    try:
        weakref.ref(
            source,
            lambda _ref, k=key:
                _LABEL_ITERATOR_CONSUMED.discard(k))
    except TypeError:
        pass
    else:
        _LABEL_ITERATOR_CONSUMED.add(key)
    _LABEL_ITERATOR_CACHE[key] = (source, items)
    while len(_LABEL_ITERATOR_CACHE) > 128:
        _LABEL_ITERATOR_CACHE.pop(
            next(iter(_LABEL_ITERATOR_CACHE)))
    return items, False


def _label_source_children(item, visited):
    """Children of a label container shape, or None
    for a leaf, lane 5908 and lane 5915: mappings
    read keys and values, nested containers, dict
    views, custom iterables and iterator sources
    read through the same known label reading, and
    a shared or cyclic container expands once by
    visited identity, so a shared sublist nested
    deep cannot expand without bound. The second
    value fails closed for an evicted consumed
    iterator source."""
    if isinstance(item, (str, bytes, bytearray,
                         memoryview, array.array)):
        return None, False
    if id(item) in visited:
        return [], False
    if isinstance(item, collections.abc.Mapping):
        visited.add(id(item))
        return list(item.keys()) + list(item.values()), False
    if isinstance(item, (list, tuple)):
        visited.add(id(item))
        return item, False
    if isinstance(item, (set, frozenset,
                         collections.deque,
                         collections.UserList,
                         collections.abc.MappingView)):
        visited.add(id(item))
        return list(item), False
    if hasattr(item, "__next__"):
        visited.add(id(item))
        items, evicted = _materialise_iterator(item)
        return list(items), evicted
    if isinstance(item, collections.abc.Iterable):
        visited.add(id(item))
        items = []
        try:
            for child in item:
                if len(items) >= _LABEL_SOURCE_BOUND:
                    break
                items.append(child)
        except Exception:  # noqa: BLE001 - keep items read
            pass
        return items, False
    return None, False


def _labels(v):
    out = []
    if not isinstance(v, dict):
        return out
    for key in ("labels", "gate_labels"):
        val = v.get(key)
        if isinstance(val, (str, bytes, bytearray,
                            memoryview, array.array)):
            # One string is one label, the same reading
            # leg_parity.gate_label_list applies on the slip
            # side, lane 5758: a string stale label must not
            # evade the board stale fence. A bytes label
            # value reads the same way, lane 5908.
            text = _label_text(val)
            if text and text.strip():
                # Label text capped, lane 5879: known
                # labels are short, and an oversized
                # label never carries whole downstream.
                # A known label reads canonical, lane
                # 5900, invisible padding and case
                # normalised before the comparison.
                out.append(_known_gate_label(text)
                           or text.strip()[:_STAMP_TEXT_CAP])
        elif val is not None:
            # A dict reads as its keys and values, lane
            # 5787 and lane 5915: a dict stale label
            # must not fence on the slip side and evade
            # here. Nested containers, bytes items,
            # custom iterables and generator labels
            # read through the same known label
            # reading, lane 5908 and lane 5915, shared
            # and cyclic containers expand once, so a
            # stale label cannot hide inside a nested
            # list or a shared sublist either. Known
            # labels read wherever they sit, lane 5900:
            # the whole recorded list is scanned for
            # known labels with bounded output, each
            # known label named once, so padding the
            # list past a scan bound cannot hide a
            # fence or ranking label. Unknown labels
            # stay bounded to the first bound, lane
            # 5888, so a junk flood cannot make every
            # reading carry a million labels.
            found = set()
            index = 0
            visited = set()
            stack = [val]
            while stack:
                item = stack.pop()
                if type(item) is not str:
                    children, evicted = \
                        _label_source_children(item, visited)
                    if children is not None:
                        if evicted and \
                                "evidence_audit_stale" \
                                not in found:
                            found.add("evidence_audit_stale")
                            out.append("evidence_audit_stale")
                        stack.extend(reversed(children))
                        continue
                    if isinstance(item, (bool, int, float,
                                         complex)) \
                            or item is None:
                        # A numeric item is never a label,
                        # lane 5915, and a range or numeric
                        # flood stays cheap to scan.
                        index += 1
                        continue
                if type(item) is str and \
                        _plain_label_cannot_canonicalise(
                            item, _KNOWN_GATE_LABELS):
                    # Plain label fast path, lane 5908
                    # and lane 5915: a million junk
                    # labels must stay cheap to scan for
                    # a known label past the bound, and
                    # a plain lower case ascii label
                    # folds only to itself.
                    if item in _KNOWN_GATE_LABELS:
                        if item not in found:
                            found.add(item)
                            out.append(item)
                    elif index < _TEXT_NODE_BOUND and item:
                        out.append(item[:_STAMP_TEXT_CAP])
                    index += 1
                    continue
                text = _label_text(item)
                if text is None:
                    index += 1
                    continue
                known = _known_gate_label(text)
                if known is not None:
                    if known not in found:
                        found.add(known)
                        out.append(known)
                    index += 1
                    continue
                if index < _TEXT_NODE_BOUND:
                    text = text.strip()[:_STAMP_TEXT_CAP]
                    if text:
                        out.append(text)
                index += 1
    return out


def arbiter_final(v):
    """One definition, shared with the clean pool and slips.

    Explicit stamp only, lane 229 on 25 December 2026: mode
    live alone also rides No bet rows that keep the Arbiter
    record for scoring and rows whose final was refused, so
    it never proves a signed final. An explicit false stamp
    wins over a copied source label.
    """
    if not isinstance(v, dict):
        # A non-dict row carries no signed identity, lane
        # 5758: fail closed instead of raising.
        return False
    try:
        import leg_parity
        return leg_parity.arbiter_final(v)
    except Exception:  # noqa: BLE001 - recorded stamp stands
        v = v or {}
        if v.get("arbiter_final") is True:
            return True
        if v.get("arbiter_final") is False:
            return False
        return v.get("source") == "arbiter_final"


RANKING_LABELS = ("negative_ev", "negative_value_edge",
                  "story_unaligned", "audit_weakly_supported",
                  "data_thin", "thin_data")


def ranking_labels(v):
    """Ranking labels named honestly. On an Arbiter final they
    rank the leg behind cleaner legs. They never fence it."""
    v = _row(v)
    labels = set(_labels(v))
    out = [name for name in RANKING_LABELS if name in labels]
    if v.get("thin_data") and "thin_data" not in out:
        out.append("thin_data")
    if accepted_audit_label(v) == "WEAKLY_SUPPORTED" \
            and "audit_weakly_supported" not in out:
        out.append("audit_weakly_supported")
    return out


def _audit_key(audit):
    """Stamped selection key of an audit, or None when unbound."""
    if not isinstance(audit, dict):
        return None
    key = audit.get("evidence_key")
    if not isinstance(key, dict):
        if not audit.get("audited_market"):
            return None
        key = {"eventId": audit.get("audited_eventId"),
               "market": audit.get("audited_market"),
               "outcome": audit.get("audited_outcome"),
               "specifier": audit.get("audited_specifier"),
               "odds": audit.get("audited_odds")}
    if not key.get("market") or not key.get("outcome") \
            or _num(key.get("odds")) is None:
        return None
    return key


def _audit_bound(audit, v):
    """Exact final-selection binding: event, market, line
    (specifier), outcome and odds must all match the shipped
    pick. An odds refresh alone (1.45 to 1.46 on the same
    market) makes the old audit stale, never fresh by
    assumption: the cure is a fresh audit at the final price,
    not a relaxed binding (Q4)."""
    key = _audit_key(audit)
    if key is None or not isinstance(v, dict):
        return False
    if key.get("eventId") and key.get("eventId") != v.get("eventId"):
        return False
    return (_text(key.get("market") or "").strip()
            == _text(v.get("market") or "").strip()
            and _text(key.get("outcome") or "").strip()
            == _text(v.get("outcome") or "").strip()
            and _text(key.get("specifier") or "").strip()
            == _text(v.get("specifier") or "").strip()
            and _num(key.get("odds")) == _num(v.get("odds")))


def _audit_label_text(value):
    """Audit label reading, lane 5888, lane 5900,
    lane 5908 and lane 5915: padding, invisible
    default ignorable and control characters, case,
    separators, fullwidth and homoglyph letters and
    combining marks are normalised before the cap
    and before every known label comparison, so a
    padded, split or respelled NOT_SUPPORTED or
    UNVERIFIABLE stamp reads as that label in direct
    stamps, bound audit verdicts and audit label
    lists alike, never as blank spaces that evade
    the fence or the printed ranking evidence. A
    list, tuple, set, dict, bytes, nested, custom
    iterable or generator verdict reads through the
    same reading, shared containers expand once, a
    known label past any junk bound still reads, and
    the strongest fence label wins. Honest labels
    read exactly, upper case as before."""
    children, evicted = _label_source_children(value, set())
    if children is not None:
        # Container verdict, lane 5908 and lane 5915:
        # a known audit label recorded inside a list
        # or nested shape reads as that label, fail
        # closed, with the strongest fence label
        # winning. An evicted consumed generator
        # verdict fails closed the same way.
        if evicted:
            return "NOT_SUPPORTED"
        found = []
        visited = {id(value)}
        stack = list(reversed(children))
        while stack:
            item = stack.pop()
            item_children, item_evicted = \
                _label_source_children(item, visited)
            if item_children is not None:
                if item_evicted:
                    return "NOT_SUPPORTED"
                stack.extend(reversed(item_children))
                continue
            if isinstance(item, (bool, int, float,
                                 complex)) or item is None:
                continue
            text = _label_text(item)
            if text is not None:
                known = _canonical_label(
                    text, _KNOWN_AUDIT_LABELS)
                if known is not None:
                    found.append(known)
        for label in ("NOT_SUPPORTED", "UNVERIFIABLE",
                      "WEAKLY_SUPPORTED", "SUPPORTED"):
            if label in found:
                return label
        return ""
    text = _label_text(value)
    if text is None:
        return ""
    known = _canonical_label(text, _KNOWN_AUDIT_LABELS)
    if known is not None:
        return known
    return _text(
        _strip_invisible_label(text).strip(),
        _STAMP_TEXT_CAP).upper()


def audit_state(v):
    """The one audit truth for a shipped pick.

    Returns {label, stale, bound, audit}. The audit bound to
    the exact final selection judges it. A stale or unbound
    audit never supports the pick: SUPPORTED and
    WEAKLY_SUPPORTED read UNVERIFIABLE (watchlist, Q4) and
    NOT_SUPPORTED stays NOT_SUPPORTED. That label fences an
    unsigned row and ranks a signed Arbiter final behind
    cleaner legs with the label printed, lane 213 and lane
    229 on 25 December 2026, because downstream code must
    not watchlist or erase what Arbiter signed. A stale
    audit still fences every row, signed included, until a
    fresh audit on the exact final leg passes.
    NOT_SUPPORTED recorded in any location wins as the label,
    fail closed. Header, cards, headline pool and slip pool
    all read this one label, so they cannot disagree."""
    v = v if isinstance(v, dict) else {}
    direct = []
    for key in ("evidence_audit_accepted_verdict",
                "evidence_audit_verdict", "evidence_verdict",
                "audit_label"):
        if v.get(key):
            direct.append(_audit_label_text(v[key]))
    gv = v.get("goal_verifier") or {}
    # Every recorded audit location counts (20 Dec drift port):
    # top level, goal_verifier and engine_selfcheck, both audit
    # names. Reading only goal_verifier let an exact-leg
    # UNVERIFIABLE hide behind a WEAKLY_SUPPORTED stamp.
    audits = []
    for holder in (v, gv, v.get("engine_selfcheck") or {}):
        if isinstance(holder, dict):
            audits += [holder.get(name) for name in
                       ("evidence_audit", "swap_target_audit")
                       if isinstance(holder.get(name), dict)
                       and holder.get(name)]
    bound = next((a for a in audits if _audit_bound(a, v)), None)
    audit_labels = [_audit_label_text(
                        a.get("verdict_before_downgrade")
                        or a.get("verdict") or "")
                    for a in audits]
    if "NOT_SUPPORTED" in direct or "NOT_SUPPORTED" in audit_labels:
        # A NOT_SUPPORTED stamp in any recorded location is
        # never dropped because the price moved after it.
        return {"label": "NOT_SUPPORTED", "stale": bound is None,
                "bound": bound is not None,
                "audit": bound or (audits[0] if audits else None)}
    if bound is not None and not v.get("evidence_audit_stale"):
        # Fail closed on a conflicting UNVERIFIABLE recorded
        # elsewhere, unless it is a stamped audit of a different
        # (stale) selection that the fresh bound audit replaces.
        conflict = "UNVERIFIABLE" in direct or any(
            label == "UNVERIFIABLE" and a is not bound
            and _audit_key(a) is None
            for a, label in zip(audits, audit_labels))
        if conflict:
            return {"label": "UNVERIFIABLE", "stale": False,
                    "bound": True, "audit": bound}
        label = bound.get("verdict_before_downgrade") \
            or bound.get("verdict")
        return {"label": _audit_label_text(label) or None,
                "stale": False, "bound": True, "audit": bound}
    if audits:
        preferred = gv.get("swap_target_audit") \
            if isinstance(gv, dict) and gv.get("action") == "SWAP" \
            else (gv.get("evidence_audit")
                  if isinstance(gv, dict) else None)
        audit = preferred if isinstance(preferred, dict) \
            and preferred else audits[0]
        original = _audit_label_text(
            audit.get("verdict_before_downgrade")
            or audit.get("verdict") or "")
        stamped = any(_audit_key(a) is not None for a in audits)
        if "UNVERIFIABLE" in direct and not stamped:
            return {"label": "UNVERIFIABLE", "stale": False,
                    "bound": False, "audit": audit}
        if not stamped and not v.get("evidence_audit_stale"):
            # An unstamped blocking audit in any location wins
            # over a supported one elsewhere, fail closed.
            for a, label in zip(audits, audit_labels):
                if label in ("NOT_SUPPORTED", "UNVERIFIABLE"):
                    return {"label": label, "stale": False,
                            "bound": False, "audit": a}
            # Legacy unstamped audit: no stamp proves it judged
            # a different selection, and coherence normalise
            # downgrades these in the pipeline. Accept the
            # recorded label here so every reader agrees; a
            # stamped audit that mismatches the shipped pick
            # is the stale case below and never supports it.
            return {"label": original or None, "stale": False,
                    "bound": False, "audit": audit}
        label = "NOT_SUPPORTED" if original == "NOT_SUPPORTED" \
            else "UNVERIFIABLE"
        return {"label": label, "stale": True, "bound": False,
                "audit": audit}
    if v.get("evidence_audit_stale"):
        return {"label": "UNVERIFIABLE", "stale": True,
                "bound": False, "audit": None}
    label = next((x for x in direct if x), None)
    return {"label": label, "stale": False, "bound": False,
            "audit": None}


def accepted_audit_label(v):
    """Accepted audit label, capped and padding
    stripped at the audit state root, lane 5879 and
    lane 5888: known labels are short, an oversized
    recorded label never prints or stamps whole
    through watchlist or board data, and a padded
    known label still reads as that label."""
    return audit_state(v)["label"]


def _audit_label(v):
    return accepted_audit_label(v)


def audit_stale(v):
    """Stale evidence audit, wherever recorded. A stale audit
    judged a different pick, so it never slips: a fresh audit on
    the exact final leg is required first, fail closed.

    One definition over every location and label shape
    audit_state and leg_parity already read, lane 5787: the
    top level stamps, the stale label in string, list, tuple,
    set or dict form, and a stale stamp inside either audit
    name in the top level, goal_verifier or engine_selfcheck
    holder. A stamped audit bound to a different selection is
    stale the same way audit_state judges it, unless a bound
    audit on the exact final leg replaces it. The stamped
    reading is label aware, lane 5805: the exemption applies
    only when every stamped mismatch audit itself carries
    NOT_SUPPORTED, so that stamp alone stays ranking
    evidence on the signed final and never becomes a stale
    fence here, while a separate NOT_SUPPORTED label cannot
    mask a stamped UNVERIFIABLE or SUPPORTED mismatch, and
    an explicit stale stamp above still fences every row,
    signed included."""
    v = v if isinstance(v, dict) else {}
    if v.get("evidence_audit_stale") is True \
            or v.get("audit_stale") is True \
            or "evidence_audit_stale" in _labels(v):
        return True
    audits = []
    gv = v.get("goal_verifier")
    for holder in (v, gv, v.get("engine_selfcheck")):
        if isinstance(holder, dict):
            audits += [holder.get(name) for name in
                       ("evidence_audit", "swap_target_audit")
                       if isinstance(holder.get(name), dict)
                       and holder.get(name)]
    if any(audit.get("evidence_stale") is True
           or audit.get("stale") is True for audit in audits):
        return True
    stamped = [a for a in audits if _audit_key(a) is not None]
    if stamped and not any(_audit_bound(a, v) for a in audits):
        # Exemption only when every stamped mismatch audit
        # itself carries NOT_SUPPORTED, lane 5805: a direct
        # label or a second unstamped audit must not mask a
        # stamped mismatch audit_state calls stale.
        return any(
            _audit_label_text(
                a.get("verdict_before_downgrade")
                or a.get("verdict") or "")
            != "NOT_SUPPORTED" for a in stamped)
    return False


def audit_blocked(v):
    """True when the audit label fences this row from slips.

    NOT_SUPPORTED fences an unsigned row. On the exact signed
    Arbiter final it is ranking evidence only, the same scope
    slip eligibility, slip admission, booking parity and the
    release gate already apply, so the card can never call a
    final watchlist while the slip builder admits it. A stale
    audit still fences every row here. UNVERIFIABLE fences
    every row except the exact signed corners final, lane
    5654: slip admission and the release gate already treat
    that label as printed ranking evidence on a signed final,
    so the card must not watchlist a signed corners pick the
    builder admits. An unsigned corners leg still needs a
    SUPPORTED audit in gate_pass below.
    Synthetic legs keep the audit fence only in the signed
    leg own market (A1 adopted 25 Dec 2026 under Peter
    delegated approval); cross-market legs are labelled
    and penalty-ranked, named in leg_parity.
    """
    if audit_stale(v):
        return True
    label = accepted_audit_label(v)
    if label == "UNVERIFIABLE":
        return not (arbiter_final(v) and _is_corners(v))
    if label == "NOT_SUPPORTED":
        return not arbiter_final(v)
    return False


def _is_corners(v):
    """Corners identity by the one market register reading.

    The register classifies any market name containing corner
    as corners, singular included (Total Corner, Corner
    Handicap), and the family stamp reads the same way, so
    the card fence can never split from the register on the
    singular shape in either direction, lane 5728: a signed
    singular final ships, and an unsigned singular leg still
    needs a SUPPORTED audit. Only real string values count,
    lane 5758: the family stamp stripped and lowercased, and
    a real string market name. Containers, bytes, numbers
    and booleans fail closed as not corners, so a malformed
    row can never gain the exemption from a representation,
    and an honest padded stamp still counts. A blank or
    container primary stamp is no stamp at all, lane 5779:
    the first usable string stamp with non-blank content
    across market_family then family judges, so an honest
    non-corners primary still governs over the secondary.
    """
    if not isinstance(v, dict):
        return False
    fam = ""
    for key in ("market_family", "family"):
        raw_fam = v.get(key)
        if isinstance(raw_fam, str) and raw_fam.strip():
            fam = raw_fam.strip().lower()
            break
    market = v.get("market")
    return fam in ("corner", "corners") or (
        isinstance(market, str)
        and "corner" in market.lower())


def _is_clean_sheet(v):
    v = _row(v)
    fam = _text(v.get("market_family")
              or v.get("family") or "").lower()
    market = _text(v.get("market") or "").lower()
    return fam == "clean_sheet" or "clean sheet" in market \
        or "win to nil" in market


def _corners_lambda_sourced(v):
    v = _row(v)
    rec = v.get("corners_lambda")
    if isinstance(rec, dict) and rec.get("source") and (
            _num(rec.get("total")) is not None
            or _num(rec.get("home")) is not None):
        return True
    fam = _mapping(
        _mapping(v.get("evaluated_families")).get("corners"))
    return "Corner lambdas" in _text(fam.get("reason") or "")


CLEAN_BAND_LB_EV_PTS = -21.8  # Q11: clean slips admit LB EV to here


def _speculative_only(v):
    """Mirror slip_builder.speculative_labels: M1 and weak story
    disagreement keep a leg off clean slips, Lottery only."""
    v = _row(v)
    gv = v.get("goal_verifier") or {}
    if isinstance(gv, dict) and _text(gv.get("trigger") or "") == "M1":
        return True
    if v.get("story_disagrees") is True:
        if (_audit_label(v) or "").upper() in (
                "WEAKLY_SUPPORTED", "UNVERIFIABLE"):
            return True
        tier = _num(v.get("story_data_100"))
        if tier is not None and tier < 50.0:
            return True
    return False


def _under_direction(v):
    """Under direction by the one market register shape set.

    This copy missed Or Under combos, Both Halves shapes,
    low Goal Bounds and To Score In Both Halves No, so a
    banned leg could read slip eligible on the board card
    while the validator banned it. Delegate to the register
    helper the slip builder also reads. The old local shapes
    stand only as an import fallback, never as the rule.
    """
    row = _row(v)
    try:
        from market_register import is_under_direction
        return is_under_direction(
            row.get("market"), row.get("outcome"),
            row.get("market_family") or row.get("family"))
    except Exception:
        outcome = _text(row.get("outcome") or "").strip().lower()
        market = _text(row.get("market") or "").strip().lower()
        if outcome.startswith("under") or outcome in (
                "gg no", "btts no"):
            return True
        return ("both teams" in market or "btts" in market) \
            and outcome == "no"


_PROBE_NUMERIC_KEYS = frozenset({
    "confidence", "odds", "lb_ev", "lb_chance", "c_hat",
    "ev_value", "implied_prob", "p_win_pct", "p_lose_pct",
    "p_push_pct", "audited_odds", "bound_odds",
    "ranking_penalty_pts"})

# Probe walk bounds, lane 5861: an honest verdict row
# nests a handful of levels and carries far fewer nodes,
# so depth past 64 or nodes past 100,000 is corrupt
# proof, never a row the probe must copy whole.
_PROBE_MAX_DEPTH = 64
_PROBE_MAX_NODES = 100000


def _bounded_probe(row):
    """(probe_copy, hostile, breach) from one iterative
    bounded walk, lane 5861 and lane 5870: numeric
    fields sanitised on the copy, a huge or non-finite
    admission number nested included reads hostile,
    container width judged against the remaining node
    budget before any copy or child allocation, and
    deep nesting, a cycle or a width or node flood
    reads as a bound breach. A
    shared reference is copied and scanned once through
    the memo, so a graph that doubles at each level
    stays linear. Honest values copy exactly, tuples
    keep their type, and the verdict itself is never
    stamped."""
    holder = {}
    memo = {}
    ancestors = set()
    nodes = 0
    hostile = False
    # Enter events carry (value, depth, parent, key); exit
    # events close the ancestor set and convert a tuple
    # placeholder back to a tuple in its parent.
    stack = [(False, row, 0, holder, "root")]
    while stack:
        is_exit, value, depth, parent, key = stack.pop()
        if is_exit:
            ancestors.discard(id(value))
            if isinstance(value, tuple):
                converted = tuple(parent[key])
                memo[id(value)] = converted
                parent[key] = converted
            continue
        nodes += 1
        if nodes > _PROBE_MAX_NODES or depth > _PROBE_MAX_DEPTH:
            return None, hostile, True
        if isinstance(value, (dict, list, tuple)):
            if id(value) in ancestors:
                return None, hostile, True
            if id(value) in memo:
                parent[key] = memo[id(value)]
                continue
            # Breadth judged before allocation, lane
            # 5870: width past the remaining node budget
            # is a bound breach without copying the
            # container or pushing a stack entry per
            # child, so a flood cannot allocate whole
            # before the node cap judges it.
            if len(value) > _PROBE_MAX_NODES - nodes:
                return None, hostile, True
            copied = {} if isinstance(value, dict) else \
                [None] * len(value)
            memo[id(value)] = copied
            parent[key] = copied
            ancestors.add(id(value))
            stack.append((True, value, depth, parent, key))
            if isinstance(value, dict):
                items = list(value.items())
                for item_key, item in items:
                    if item_key in _PROBE_NUMERIC_KEYS \
                            and isinstance(item, (int, float)) \
                            and not isinstance(item, bool) \
                            and _num(item) is None:
                        hostile = True
                for item_key, item in reversed(items):
                    stack.append((False, item, depth + 1,
                                  copied, item_key))
            else:
                for index in range(len(value) - 1, -1, -1):
                    stack.append((False, value[index],
                                  depth + 1, copied, index))
            continue
        if isinstance(value, (int, float)) \
                and not isinstance(value, bool) \
                and _num(value) is None:
            parent[key] = None
        else:
            parent[key] = value
    return holder.get("root"), hostile, False


def _clean_pool_probe(v):
    """(admission_reasons, shippable) from leg_parity, the same
    admission the slip builder clean pool uses, judged on a copy
    so presentation never stamps the verdict. Import failure
    fails closed: no proof, no slip-eligible label. A probe
    failure, a hostile admission number or a probe bound
    breach reads the same way, lane 5848 and lane 5861."""
    try:
        import leg_parity
    except Exception:  # noqa: BLE001 - fail closed, named below
        return ["clean_pool_unavailable"], False
    probe, hostile, breach = _bounded_probe(_row(v))
    if hostile or breach:
        # A huge or non-finite admission number is corrupt
        # proof, lane 5848, and a deep, cyclic or flooded
        # row is corrupt proof, lane 5861: sanitising
        # either away would let the leg ship on the
        # remaining fields, so the probe reads unavailable
        # and not shippable.
        return ["clean_pool_unavailable"], False
    try:
        leg_parity.ensure_lb_fields(probe)
        return (leg_parity.admission_reasons("single_pick", probe),
                leg_parity.shippable_proof_ok(probe))
    except Exception:  # noqa: BLE001 - fail closed, lane 5848
        return ["clean_pool_unavailable"], False


def gate_pass(v, booking_time=None):
    """Slip-eligible means in the clean pool slips are built from.

    One rule for header, cards and pool (20 Dec 2026: header said
    0 slip-eligible while slips booked from the same pool).
    The rule is the slip builder clean-pool admission: a bookable
    SELECTION, not thin, not Under or GG-No, no audit bar
    (NOT_SUPPORTED on an unsigned row, UNVERIFIABLE except on
    the exact signed corners final, or stale audit, fresh
    audit required; NOT_SUPPORTED on the exact signed Arbiter
    final ranks behind cleaner legs and never watchlists it,
    lane 229), not speculative-only, and
    leg_parity admission
    (coherence proven) with shippable probability proof.
    Ranking labels (negative EV, story disagreement, weak audit,
    and negative lb_ev below the former clean floor since Peter
    discarded that fence on 24 Dec 2026) rank a leg behind
    cleaner legs; they do not fence it, and
    the card wording still never calls it value at or below
    zero headline EV (Q2).
    """
    # Non-dict row fails closed through _row, lane 5805.
    v = _row(v)
    if v.get("verdict") != "SELECTION":
        return False
    nested = v.get("one_engine") if isinstance(
        v.get("one_engine"), dict) else {}
    if v.get("slip_eligible") is False \
            or nested.get("slip_eligible") is False:
        return False
    if booking_time is not None and not bookable(v, booking_time):
        return False
    final = arbiter_final(v)
    if not final and (v.get("thin_data")
                      or v.get("verdict_thin_data")
                      or v.get("story_thin_data")):
        return False
    if _under_direction(v) or audit_blocked(v):
        return False
    if _speculative_only(v) and not final:
        return False
    # Corners and clean-sheet legs need a SUPPORTED audit in
    # the slip pool, and a corners leg needs its sourced
    # lambda on record, so the card cannot split from slips.
    # A signed Arbiter final is exempt from both readings for
    # the same reason audit_blocked scopes it: slip admission
    # has no supported-only fence and treats a missing corners
    # lambda as a printed label with a ranking penalty, never
    # an admission fence (lane 284). The card must not
    # watchlist what Arbiter signed and the builder admits.
    # Headlines keep the stricter bar in headline_pass.
    if not final and (_is_corners(v) or _is_clean_sheet(v)) \
            and accepted_audit_label(v) != "SUPPORTED":
        return False
    if not final and _is_corners(v) \
            and not _corners_lambda_sourced(v):
        return False
    reasons, shippable = _clean_pool_probe(v)
    return not reasons and shippable


def watchlist_reason(v, booking_time=None):
    """Plain reason a pick is watchlist, naming every blocker.
    Empty string when the pick is slip-eligible."""
    # Non-dict row fails closed through _row, lane 5805.
    v = _row(v)
    if gate_pass(v, booking_time):
        return ""
    parts = []
    if booking_time is not None and started(v, booking_time):
        parts.append("kicked off or inside the 30 minute booking "
                     "buffer")
    if v.get("verdict") != "SELECTION":
        parts.append("not a selection")
    nested = v.get("one_engine") if isinstance(
        v.get("one_engine"), dict) else {}
    if v.get("slip_eligible") is False \
            or nested.get("slip_eligible") is False:
        parts.append("marked as not allowed in slips by the checks")
    if not arbiter_final(v) and (v.get("thin_data")
                                 or v.get("verdict_thin_data")
                                 or v.get("story_thin_data")):
        parts.append("thin data")
    if _under_direction(v):
        parts.append("Under or GG-No direction never slips")
    label = (_audit_label(v) or "").upper()
    if label == "NOT_SUPPORTED" and not arbiter_final(v):
        parts.append("the evidence check did not support it, so it cannot enter any slip")
    elif label == "NOT_SUPPORTED":
        # Signed final held by some other named blocker. The
        # audit label is ranking evidence on this row, never
        # the fence, and the sentence must not claim it is.
        parts.append("the evidence check did not support it; "
                     "Arbiter signed it as the final selection, "
                     "so that label ranks it behind cleaner "
                     "legs and does not fence it")
    elif label == "UNVERIFIABLE" and not (
            arbiter_final(v) and _is_corners(v)):
        parts.append("the evidence check could not verify it, so it is analysis only")
    if audit_stale(v):
        state = audit_state(v)
        key = _audit_key(state["audit"] or {}) or {}
        detail = ""
        if key.get("odds") is not None:
            # Printed stale detail capped, lane 5870.
            detail = ("stale: audited %s %s at %s, shipped at "
                      "%s; " % (_text(key.get("market"),
                                      _STAMP_TEXT_CAP)
                                or "an unrecorded market",
                                _text(key.get("outcome"),
                                      _STAMP_TEXT_CAP),
                                _text(key.get("odds"),
                                      _STAMP_TEXT_CAP),
                                _text(v.get("odds"),
                                      _STAMP_TEXT_CAP)))
        parts.append("evidence audit is stale, " + detail +
                     "so a fresh audit on the exact final leg "
                     "is required before slip use")
    if _speculative_only(v) and not arbiter_final(v):
        parts.append("speculative only, Lottery labelled, never a "
                     "clean slip")
    if not arbiter_final(v) and (_is_corners(v)
            or _is_clean_sheet(v)) \
            and accepted_audit_label(v) != "SUPPORTED":
        kind = "corners" if _is_corners(v) else "clean-sheet"
        parts.append(
            "evidence audit %s; a %s leg needs a SUPPORTED "
            "audit for slips, so this pick is watchlist only"
            % (accepted_audit_label(v) or "not recorded", kind))
    if not arbiter_final(v) and _is_corners(v) \
            and not _corners_lambda_sourced(v):
        # Unsigned only, lane 284: on the exact signed final a
        # missing corners lambda is a printed label with a
        # ranking penalty in the slip builder, never a
        # watchlist fence, so the card names no lambda fence.
        parts.append("corners lambda not sourced on record; "
                     "watchlist only")
    reasons, shippable = _clean_pool_probe(v)
    named = {"negative_lb_ev":
             "cautious value is below the clean slip limit",
             "coherence_quarantine":
             "estimated chance and fair chance from the price differ by more than 25 points, or fair chance is missing",
             "thin_data": "thin data",
             "clean_pool_unavailable":
             "clean slip admission could not be proven"}
    for reason in reasons:
        text = named.get(reason)
        if text and text not in parts:
            parts.append(text)
    if not shippable and "probability proof is missing" not in parts:
        parts.append("probability proof is missing")
    return "; ".join(parts) or "did not pass the clean slip checks"


def headline_pass(v, booking_time=None):
    """Stricter positive-proof rule for headlines only.

    Headlines crown Strongest and Best value, so they keep the
    Q1 positive-proof bar: SUPPORTED audit or an explicit
    slip-eligible stamp inside the clean band, story alignment
    recorded, fresh odds, implied probability and headline EV
    above zero outside the stamped clean band. This is a subset
    of the slip-eligible clean pool, never a second definition
    of slip-eligible: header and card labels use gate_pass."""
    # Non-dict row fails closed through _row, lane 5805.
    v = _row(v)
    if v.get("verdict") != "SELECTION":
        return False
    if v.get("slip_eligible") is False:
        return False
    if booking_time is not None and not bookable(v, booking_time):
        return False
    if booking_time is not None:
        age = _age_minutes(v, booking_time)
        if age is not None and age > ODDS_REPRICE_MINUTES \
                and not v.get("repriced_at_booking"):
            return False
    if v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        return False
    for key in ("data_score_published", "story_data_100", "data_score"):
        score = _num(v.get(key))
        if score is not None and score < 40:
            return False
    # Headlines crown Strongest and Best value, so they keep
    # the positive-proof bar even where slip eligibility now
    # ranks a signed NOT_SUPPORTED final instead of fencing
    # it. audit_blocked scopes the signed final for slips;
    # the headline check names the label itself.
    if audit_blocked(v) or _under_direction(v) \
            or accepted_audit_label(v) in (
                "NOT_SUPPORTED", "UNVERIFIABLE"):
        return False
    # Corners and clean-sheet legs need a SUPPORTED audit in
    # the slip pool (slip_builder.slip_admission). The card
    # gate requires the same, so header, card and slip pool
    # cannot split on a WEAKLY_SUPPORTED corners pick. A
    # corners leg also needs its sourced lambda on record.
    if (_is_corners(v) or _is_clean_sheet(v)) \
            and accepted_audit_label(v) != "SUPPORTED":
        return False
    if _is_corners(v) and not _corners_lambda_sourced(v):
        return False
    labels = _labels(v)
    if "story_unaligned" in labels and not v.get("pivot_exception"):
        return False
    # Standing direction rule, same as the slip pool: never
    # Under or GG-No on a card labelled slip-eligible. One
    # fence, one home through _under_direction above; the
    # inline copy missed Both Halves Under Yes. Both Halves
    # Under 1.5 - No stays allowed (Peter, 24 Dec 2026).
    if _under_direction(v):
        return False
    ev = headline_ev(v)
    lb = _num(v.get("lb_ev"))
    clean_band = (v.get("slip_eligible") is True and ev is not None
                  and ev <= 0 and lb is not None
                  and _lb_pts(lb) >= CLEAN_BAND_LB_EV_PTS)
    blocking = {"negative_ev", "negative_value_edge", "data_thin",
                "raw_edge_quarantine", "below_confidence_floor",
                "raw_edge_nonpositive"}
    if clean_band or (v.get("slip_eligible") is True
                      and ev is not None and ev > 0):
        # A stale negative label on a stamped pick whose final
        # price is positive, or inside the clean band, ranks
        # the pick; it is not a second gate the slip pool does
        # not apply (20 Dec label/pool split).
        blocking.discard("negative_ev")
        blocking.discard("negative_value_edge")
    if blocking & set(labels):
        return False
    if v.get("slip_eligible") is True:
        if ev is not None and ev <= 0:
            return lb is not None \
                and _lb_pts(lb) >= CLEAN_BAND_LB_EV_PTS
        return ev is not None
    if ev is None or ev <= 0:
        return False
    if _num(v.get("implied_prob")) is None:
        return False
    if (_audit_label(v) or "").upper() not in (
            "SUPPORTED", "WEAKLY_SUPPORTED"):
        return False
    if not v.get("odds_retrieved_at"):
        return False
    if v.get("story_aligned") is not True and \
            "story_aligned" not in labels:
        return False
    return True


def pick_label(v, booking_time=None):
    """Q1/Q6 split labels. Gate-failed picks are analysis only and
    are never called a selection recommendation."""
    # Non-dict row fails closed through _row, lane 5805.
    v = _row(v)
    if booking_time is not None and started(v, booking_time):
        return "Started, not bookable"
    if v.get("verdict") != "SELECTION":
        return "No bet"
    if gate_pass(v, booking_time):
        return "Slip-eligible"
    return "Analysis pick (watchlist)"


def headline_ev(v):
    """Q2: the one headline EV, recomputed from the GOAT probability
    (confidence, push split) and the printed odds, in points per 100
    staked. A stamped ev_value on another basis never headlines."""
    # Non-dict row fails closed through _row, lane 5821.
    v = _row(v)
    odds = _num(v.get("odds"))
    win = _num(v.get("p_win_pct"))
    if win is None:
        win = _num(v.get("confidence"))
    if odds is None or win is None or odds <= 1.0:
        return None
    lose = _num(v.get("p_lose_pct"))
    if lose is None:
        push = _num(v.get("p_push_pct")) or 0.0
        lose = max(0.0, 100.0 - win - push)
    # Arithmetic result read back through _num, lane
    # 5841: finite inputs can overflow to infinity, and
    # an overflowed result reads as not recorded.
    return _num(round(win * (odds - 1.0) - lose, 4))


def value_wording(ev):
    """Never positive-value wording when headline EV is zero or below.

    A non-numeric value reads as not recorded, lane 5835,
    never raises and never claims value."""
    ev = _num(ev)
    if ev is None:
        return "value not recorded at this price"
    if ev > 0:
        return "positive value at this price on the GOAT probability"
    return "not value at this price on the GOAT probability"


def raw_edge_diagnostic(v):
    """Raw edge stays in diagnostics, with its definition."""
    # Non-dict row fails closed through _row, lane 5821.
    raw = _num(_row(v).get("raw_edge"))
    if raw is None:
        return ""
    return ("Diagnostics: raw price margin %+.1f points before "
            "the estimated chance discount. It is not the value "
            "margin." % raw)


def _age_minutes(v, now):
    # Non-dict row fails closed through _row, lane 5821:
    # leg_odds_age reads the odds stamp through here.
    stamp = parse_time(_row(v).get("odds_retrieved_at"))
    bt = parse_time(now)
    if stamp is None or bt is None:
        return None
    return int(round((bt - stamp).total_seconds() / 60))


def leg_odds_age(v, now):
    """Q5 per-leg age, over-4h flag for the slip reprice need."""
    # Non-dict row fails closed through _row, lane 5821.
    v = _row(v)
    minutes = _age_minutes(v, now)
    if minutes is None:
        return {"minutes": None, "over_4h": None,
                "text": "odds age not recorded"}
    hours, mins = divmod(abs(minutes), 60)
    label = "%dh %02dm" % (hours, mins) if hours else "%dm" % mins
    over = minutes > ODDS_REPRICE_MINUTES
    if minutes < 0:
        return {"minutes": minutes, "over_4h": False,
                "text": "odds stamp is in the future (stamp error, "
                        "age not claimed)"}
    text = "odds age %s" % label
    if over and not v.get("repriced_at_booking"):
        text += " (over 4h: live reprice needed before slip use)"
    return {"minutes": minutes, "over_4h": over, "text": text}


def odds_age_stats(verdicts, now):
    ages = sorted(a for a in (_age_minutes(v, now)
                              for v in _rows(verdicts)
                              if isinstance(v, dict)) if a is not None)
    missing = sum(1 for v in _rows(verdicts)
                  if isinstance(v, dict)) \
        - len(ages)
    if not ages:
        return {"n": 0, "missing": missing, "median_minutes": None,
                "p90_minutes": None, "max_minutes": None,
                "share_over_4h": None}
    mid = len(ages) // 2
    median = ages[mid] if len(ages) % 2 else (ages[mid - 1] + ages[mid]) / 2
    p90 = ages[min(len(ages) - 1, math.ceil(0.9 * len(ages)) - 1)]
    over = sum(1 for a in ages if a > ODDS_REPRICE_MINUTES)
    return {"n": len(ages), "missing": missing,
            "median_minutes": median, "p90_minutes": p90,
            "max_minutes": ages[-1],
            "share_over_4h": round(over / len(ages), 4)}


def _fmt_minutes(minutes):
    # Bounded reading, lane 5841: a huge minutes value
    # reads as not recorded, never raises at formatting.
    if _num(minutes) is None or abs(minutes) > 10 ** 12:
        return "not recorded"
    hours, mins = divmod(int(round(abs(minutes))), 60)
    return "%dh %02dm" % (hours, mins) if hours else "%dm" % mins


def odds_age_header(verdicts, now):
    """Q5 truthful header: median, p90, max, share over 4h."""
    s = odds_age_stats(verdicts, now)
    if not s["n"]:
        return ("Price age: the time prices were collected was not "
                "recorded for this board, so no age is claimed. "
                "Booking checks live odds again.")
    return ("Price age when the board was built: half were %s old "
            "or less, most were %s old or less, and the oldest was "
            "%s. %.1f%% of priced fixtures were over 4 hours old "
            "(%d priced, %d with no collection time recorded). "
            "Prices over 4 hours old need a live check before slip "
            "use. Booking checks live odds again."
            % (_fmt_minutes(s["median_minutes"]),
               _fmt_minutes(s["p90_minutes"]),
               _fmt_minutes(s["max_minutes"]),
               100.0 * s["share_over_4h"], s["n"], s["missing"]))


def no_bet_reason(v, booking_time=None):
    """Q7: reason code from actual state, in a fixed precedence.
    A stale recorded code never overrides the fixture state."""
    # Non-dict row fails closed through _row, lane 5805.
    v = _row(v)
    if booking_time is not None and started(v, booking_time):
        code = "kicked_off"
    elif v.get("market") is None or _num(v.get("odds")) is None:
        code = "no_odds"
    elif v.get("pivot_failed") is True and (
            v.get("pivot_attempted") or v.get("original_under_market")
            or v.get("pivot_record")):
        # Actual pivot state only; a stale recorded code alone
        # never outranks audit or thin state below.
        code = "pivot_failed"
    elif audit_blocked(v):
        code = "audit_blocked"
    elif v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        # Explicit thin flag only: a thin coverage tier alone must
        # not swallow gate_blocked or market_unmodeled reasons.
        code = "thin_data"
    elif v.get("market_unmodeled") is True \
            or (v.get("no_bet_reason_code") == "market_unmodeled"
                and not v.get("market_family")):
        code = "market_unmodeled"
    else:
        code = "gate_blocked"
    return {"code": code, "text": _REASON_TEXT[code]}


def interim_confidence_line(scored_days=None, sample_size=None):
    """Q10 wording: interim confidence, not yet fitted calibration,
    with scored days and sample size when recorded."""
    bits = []
    # Bounded count guard, lane 5841: a huge scored days
    # or sample size reads as not recorded, never raises
    # at percent s or the comma format.
    scored = _count(scored_days)
    if scored is not None:
        bits.append("%d scored days" % scored)
    sample = _count(sample_size)
    if sample is not None:
        bits.append("sample size %s graded picks"
                    % format(sample, ","))
    evidence = (" (%s)" % ", ".join(bits)) if bits else \
        " (scored days and sample size not recorded on this board)"
    return ("Confidence is interim confidence, not yet fitted "
            "calibration%s. Read it as the engine judgement today, "
            "not as a proven hit rate." % evidence)


def assert_board_counts(rendered, verdicts):
    """Q14: printed counts must equal parsed totals or the build
    fails instead of shipping stale copy."""
    vs = [v for v in _rows(verdicts) if isinstance(v, dict)]
    actual = {"fixtures": len(vs),
              "selections": sum(1 for v in vs
                                if v.get("verdict") == "SELECTION"),
              "no_bets": sum(1 for v in vs
                             if v.get("verdict") != "SELECTION")}
    for key, value in _mapping(rendered).items():
        if key in actual and value != actual[key]:
            raise AssertionError(
                "board count mismatch: %s printed %s, parsed %s"
                % (_text(key, _STAMP_TEXT_CAP),
                   _safe_repr(value),
                   _safe_repr(actual[key])))
    return actual


# Count reconciliation and placeholder ids (20 Dec 2026, Slice B).
# A listed fixture must end up reported or excluded with a named
# reason. The 20 Dec board listed 535 fixtures and reported 526:
# 9 placeholder ids were dropped by the phantom guard with no
# exclusion surface, even though the listing carried priced
# BET_GENIUS markets for them. A placeholder id with priced,
# active markets is a real bookable fixture and must not be
# dropped. One with no bindable market may be excluded, but only
# as a named record the report, all-fixtures file and checklist
# can all show.
PLACEHOLDER_ID_RE = re.compile(r"^sr:match:11111111")


def is_placeholder_id(event_id):
    """True for sr:match:11111111-prefixed placeholder ids."""
    return bool(event_id) and bool(
        PLACEHOLDER_ID_RE.match(
            _text(event_id, _STAMP_TEXT_CAP)))


def is_srl_row(row):
    # Non-dict row fails closed through _row, lane 5835.
    row = _row(row)
    league = _text(row.get("league") or "")
    home = _text(row.get("home") or "")
    away = _text(row.get("away") or "")
    return ("srl" in league.lower()
            or home.strip().lower().endswith(" srl")
            or away.strip().lower().endswith(" srl"))


def _odds_num(value):
    """Priced odds reading: finite numbers only, lane 5838.

    A huge integer overflows float() and an infinite price
    is not a price, so both read as unpriced, never raise
    and never count as a bindable market.
    """
    if isinstance(value, bool):
        return None
    try:
        odds = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return odds if math.isfinite(odds) else None


def _market_bindable(market):
    """One market binds when it has a priced, active outcome."""
    if not isinstance(market, dict):
        return False
    outcomes = market.get("outcomes")
    if isinstance(outcomes, dict):
        inactive_raw = (market.get("inactive_outcomes")
                        or market.get("outcomes_inactive") or [])
        inactive = {_text(x) for x in inactive_raw} \
            if isinstance(inactive_raw,
                          (list, tuple, set, frozenset, dict)) \
            else set()
        return any(_text(desc) not in inactive
                   and (_odds_num(odds) or 0) > 1
                   for desc, odds in outcomes.items())
    if isinstance(outcomes, list):
        return any(isinstance(o, dict)
                   and o.get("isActive") not in (0, False, "0")
                   and (_odds_num(o.get("odds")) or 0) > 1
                   for o in outcomes)
    return False


def bindable_market_count(row):
    """Priced, active markets on a fixture, event or verdict row.

    Reads the listing snapshot, the event odds packet, or a raw
    markets list, whichever carries the most bindable markets.
    A stamped count from acquisition also counts: slim gate rows
    keep scalar stamps but drop outcome payloads, so the stamp
    is the proof that travels to the checklist and validator.
    A bare market total with no priced outcome is not proof.
    """
    if not isinstance(row, dict):
        return 0
    counts = []
    sources = [row.get("listing_markets"),
               (row.get("odds") or {}).get("markets")
               if isinstance(row.get("odds"), dict) else None,
               row.get("markets")
               if isinstance(row.get("markets"), list) else None]
    for markets in sources:
        if isinstance(markets, list):
            counts.append(sum(1 for m in markets
                              if _market_bindable(m)))
    if row.get("placeholder_markets_bind") is True:
        stamped = _count(row.get("placeholder_bindable_markets"))
        if stamped is not None:
            counts.append(stamped)
    return max(counts) if counts else 0


def placeholder_markets_bind(row):
    """True when a placeholder id carries bindable markets."""
    return (isinstance(row, dict)
            and is_placeholder_id(row.get("eventId"))
            and bindable_market_count(row) > 0)


def stamp_placeholder(row):
    """Stamp the placeholder probe result on a row, in place."""
    if isinstance(row, dict) and is_placeholder_id(row.get("eventId")):
        count = bindable_market_count(row)
        row["placeholder_id"] = True
        row["placeholder_bindable_markets"] = count
        row["placeholder_markets_bind"] = count > 0
    return row


def _listed_market_total(row):
    # Non-dict row fails closed through _row, lane 5835.
    row = _row(row)
    for key in ("markets", "marketCount_listing", "market_count"):
        value = _count(row.get(key))
        if value is not None:
            return value
    odds = row.get("odds")
    if isinstance(odds, dict):
        value = _count(odds.get("market_count"))
        if value is not None:
            return value
        if isinstance(odds.get("markets"), list):
            return len(odds["markets"])
    if isinstance(row.get("listing_markets"), list):
        return len(row["listing_markets"])
    return None


def exclusion_record(row, reason_code=None, reason=None):
    """One named exclusion record for a listed fixture."""
    # Non-dict row fails closed through _row, lane 5835:
    # the record carries empty identity fields and the
    # named unexplained reason, never raises.
    row = _row(row)
    bindable = bindable_market_count(row)
    if reason_code is None:
        if is_srl_row(row):
            reason_code = "srl_simulated"
            reason = reason or ("Simulated fixture (SRL), excluded "
                                "from analysis by the standing guard")
        elif is_placeholder_id(row.get("eventId")) and bindable:
            reason_code = "placeholder_id_bindable_markets_excluded"
            reason = reason or (
                "Placeholder id with %d bindable market(s) was "
                "excluded; a real fixture must not be dropped"
                % bindable)
        elif is_placeholder_id(row.get("eventId")):
            reason_code = "placeholder_id_no_bindable_markets"
            reason = reason or (
                "Placeholder id with no bindable market in the "
                "listing, so there is nothing to price or book")
        else:
            reason_code = "no_verdict_unexplained"
            reason = reason or ("Listed fixture has no verdict and "
                                "no recorded exclusion reason")
    # Identity stamps read through _stamp_scalar, lane 5848, so
    # a huge integer identity value reads as not recorded
    # and the record stays serialisable.
    return {
        "eventId": _stamp_scalar(row.get("eventId")),
        "home": _stamp_scalar(row.get("home")),
        "away": _stamp_scalar(row.get("away")),
        "league": _stamp_scalar(row.get("league")),
        "kickoff_wat": _stamp_scalar(row.get("kickoff_wat")
                              or row.get("ko")),
        "event_source": _stamp_scalar(row.get("event_source")),
        "market_count": _listed_market_total(row),
        "bindable_markets": bindable,
        "reason_code": _stamp_scalar(reason_code),
        "reason": _stamp_scalar(reason),
    }


def split_placeholder_fixtures(rows):
    """Split listed rows into (kept, excluded records).

    Placeholder rows with bindable markets are kept and stamped.
    Placeholder rows with none are excluded as named records.
    Every other dict row is kept untouched. A non-dict row
    drops, lane 5848 decision, so the shape fails closed
    as no row, matching the lane 5835 expectation and the
    whole file non-dict rule.
    """
    kept, excluded = [], []
    for row in _rows(rows):
        if not isinstance(row, dict):
            continue
        if is_placeholder_id(row.get("eventId")):
            stamp_placeholder(row)
            if row["placeholder_markets_bind"]:
                kept.append(row)
            else:
                excluded.append(exclusion_record(row))
        else:
            kept.append(row)
    return kept, excluded


def _row_id(row):
    if isinstance(row, dict):
        return row.get("eventId")
    return row


def reconcile_fixture_counts(listed, reported, excluded=None):
    """Listed must equal reported plus excluded, with reasons.

    listed and reported are fixture or verdict rows (or ids).
    excluded is a list of exclusion records, each with a named
    reason_code or reason. A listed row missing from both sides
    is classified here: SRL and placeholder-with-no-bindable-
    market rows become named exclusions, a placeholder row with
    bindable markets is a problem (a real fixture was dropped),
    and anything else is unexplained. Duplicates, reported rows
    that were never listed, and exclusions for unlisted rows
    are problems. Returns counts, the full excluded list,
    excluded counts by reason, problems, and ok.
    """
    listed_rows = list(_rows(listed))
    reported_rows = list(_rows(reported))
    listed_by_id = {}
    problems = []
    for row in listed_rows:
        eid = _row_id(row)
        if not eid or not _hashable(eid):
            problems.append("listed fixture with no eventId: %s"
                            % _safe_repr(row))
        elif eid in listed_by_id:
            problems.append("duplicate listed eventId %s" % _text(eid, _STAMP_TEXT_CAP))
        else:
            listed_by_id[eid] = row if isinstance(row, dict) else {
                "eventId": eid}
    # Set membership beside the ordered lists, lane
    # 5888: duplicate checks inside the row loop read
    # the set, so reconciliation cost stays linear in
    # the row count, while the ordered lists keep
    # duplicate detection and problem order exact.
    reported_ids = []
    reported_set = set()
    for row in reported_rows:
        eid = _row_id(row)
        if not eid or not _hashable(eid):
            problems.append("reported fixture with no eventId")
        elif eid in reported_set:
            problems.append("duplicate reported eventId %s" % _text(eid, _STAMP_TEXT_CAP))
        else:
            reported_ids.append(eid)
            reported_set.add(eid)
    for eid in reported_ids:
        if eid not in listed_by_id:
            problems.append(
                "reported fixture %s was never listed" % _text(eid, _STAMP_TEXT_CAP))
    # Problem text capped, lane 5870: an oversized
    # event id, team name or reason never prints whole
    # in a problem line.
    excluded_records = []
    excluded_ids = []
    excluded_set = set()
    for rec in _rows(excluded):
        if not isinstance(rec, dict) or not rec.get("eventId") \
                or not _hashable(rec.get("eventId")):
            problems.append("exclusion record with no eventId: %s"
                            % _safe_repr(rec))
            continue
        eid = rec["eventId"]
        if eid in excluded_set:
            problems.append("duplicate exclusion for %s" % _text(eid, _STAMP_TEXT_CAP))
            continue
        if eid in reported_set:
            problems.append(
                "fixture %s is both reported and excluded" % _text(eid, _STAMP_TEXT_CAP))
            continue
        if eid not in listed_by_id:
            problems.append(
                "excluded fixture %s was never listed" % _text(eid, _STAMP_TEXT_CAP))
            continue
        if not (rec.get("reason_code") or rec.get("reason")):
            problems.append(
                "excluded fixture %s has no named reason" % _text(eid, _STAMP_TEXT_CAP))
            continue
        row = listed_by_id[eid]
        if (placeholder_markets_bind(row)
                and not is_srl_row(row)
                and rec.get("reason_code") != "srl_simulated"):
            problems.append(
                "placeholder fixture %s has %d bindable market(s) "
                "but was excluded (%s); a real fixture must not "
                "be dropped" % (_text(eid, _STAMP_TEXT_CAP),
                                bindable_market_count(row),
                                _text(rec.get("reason_code")
                                      or rec.get("reason"),
                                      _STAMP_TEXT_CAP)))
            continue
        excluded_records.append(rec)
        excluded_ids.append(eid)
        excluded_set.add(eid)
    unexplained = []
    for eid, row in listed_by_id.items():
        if eid in reported_set or eid in excluded_set:
            continue
        if is_srl_row(row) or (
                is_placeholder_id(eid)
                and not placeholder_markets_bind(row)):
            rec = exclusion_record(row)
            excluded_records.append(rec)
            excluded_ids.append(eid)
            excluded_set.add(eid)
        elif placeholder_markets_bind(row):
            problems.append(
                "placeholder fixture %s (%s v %s) has %d bindable "
                "market(s) but no verdict; a real fixture was "
                "dropped with no exclusion surface"
                % (_text(eid, _STAMP_TEXT_CAP), _text(row.get("home"), _STAMP_TEXT_CAP),
                   _text(row.get("away"), _STAMP_TEXT_CAP),
                   bindable_market_count(row)))
            unexplained.append(eid)
        else:
            problems.append(
                "listed fixture %s (%s v %s) has no verdict and "
                "no named exclusion reason"
                % (_text(eid, _STAMP_TEXT_CAP), _text(row.get("home"), _STAMP_TEXT_CAP),
                   _text(row.get("away"), _STAMP_TEXT_CAP)))
            unexplained.append(eid)
    by_reason = {}
    for rec in excluded_records:
        # Unhashable reason code reads as the named reason
        # fallback, lane 5838: it passed the named reason
        # check above, so it must not raise as a dict key.
        code = _stamp_scalar(rec.get("reason_code"))
        if not isinstance(code, str) or not code:
            code = "named_reason"
        by_reason[code] = by_reason.get(code, 0) + 1
    counts = {"listed": len(listed_rows),
              "reported": len(reported_rows),
              "excluded": len(excluded_records)}
    if counts["listed"] != counts["reported"] + counts["excluded"]:
        problems.append(
            "count reconciliation failed: listed %d != reported "
            "%d + excluded %d" % (counts["listed"],
                                  counts["reported"],
                                  counts["excluded"]))
    # Both surfaces stamp through the bounded record
    # guard, lane 5861, so a huge integer identity in a
    # caller exclusion record or unexplained id reads as
    # not recorded and the surface stays serialisable.
    return {"ok": not problems, "counts": counts,
            "excluded": [_stamp_record(rec)
                         for rec in excluded_records],
            "excluded_by_reason": by_reason,
            "problems": problems,
            "unexplained_ids": [_stamp_scalar(eid)
                                for eid in unexplained]}


def future_selections(verdicts, now):
    """Bookable selections, earliest kickoff first.

    Future means kickoff is outside the booking buffer, the
    same rule the cards use. Started selections never enter
    the index, however strong they were.
    """
    rows = [v for v in _rows(verdicts)
            if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and bookable(v, now)]
    return sorted(rows, key=lambda v: (
        _text(v.get("kickoff_wat") or v.get("kickoff") or "",
              _STAMP_TEXT_CAP),
        _text(v.get("eventId") or "", _STAMP_TEXT_CAP)))


def future_selection_index(verdicts, now, anchor_by_id=None):
    """Index rows for the future selections, in kickoff order."""
    # Non-dict mapping fails closed through _mapping,
    # lane 5835.
    anchors = _mapping(anchor_by_id)
    # Identity stamps read through _stamp_scalar, lane
    # 5848, so the index surface stays serialisable.
    return [{
        "eventId": _stamp_scalar(v.get("eventId")),
        "home": _stamp_scalar(v.get("home")),
        "away": _stamp_scalar(v.get("away")),
        "league": _stamp_scalar(v.get("league")),
        "kickoff_wat": _stamp_scalar(v.get("kickoff_wat")
                                     or v.get("kickoff")),
        "market": _stamp_scalar(v.get("market")),
        "outcome": _stamp_scalar(v.get("outcome")),
        "specifier": _stamp_scalar(v.get("specifier")),
        "odds": _num(v.get("odds")),
        "confidence": _num(v.get("confidence")),
        "anchor": _stamp_scalar(
            _map_get(anchors, v.get("eventId"))),
    } for v in future_selections(verdicts, now)]


def presentation_order(fixtures, verdicts_by_id, now):
    """Future selections first, then future fixtures, then started.

    Each group stays in kickoff order. A late board with most
    fixtures already started must not bury the fixtures a
    reader can still act on under the started ones.
    """
    # Non-dict mapping and mapping value fail closed
    # through _mapping, lane 5835.
    verdicts_by_id = _mapping(verdicts_by_id)

    def key(fx):
        verdict = _mapping(_map_get(
            verdicts_by_id, fx.get("eventId")))
        probe = {"kickoff_wat": verdict.get("kickoff_wat")
                 or fx.get("kickoff_wat") or fx.get("ko")}
        if verdict.get("verdict") == "SELECTION" and bookable(
                probe, now):
            rank = 0
        elif bookable(probe, now):
            rank = 1
        else:
            rank = 2
        return (rank, _text(probe["kickoff_wat"] or "",
                            _STAMP_TEXT_CAP),
                _text(fx.get("eventId") or "",
                      _STAMP_TEXT_CAP))

    return sorted([f for f in _rows(fixtures)
                   if isinstance(f, dict)], key=key)


def postmortem_label(run_date):
    """Q14: yesterday label from the run date, never hardcoded."""
    dt = parse_time(run_date)
    if dt is None:
        try:
            dt = datetime.strptime(
                _text(run_date, _STAMP_TEXT_CAP), "%Y-%m-%d")
        except (TypeError, ValueError):
            return "Yesterday"
    try:
        yesterday = dt - timedelta(days=1)
    except OverflowError:
        # First representable date, lane 5838: no yesterday
        # exists to name, so the plain label stands.
        return "Yesterday"
    return "Yesterday (%s)" % yesterday.strftime("%-d %b")


def _present(*values):
    for value in values:
        if value is None or value is False:
            continue
        if isinstance(value, str) and value.strip().lower() in (
                "", "none", "not publicly available", "unknown"):
            continue
        if isinstance(value, (list, tuple, dict)) and not value:
            continue
        if isinstance(value, (int, float)) and not _num(value):
            continue
        return True
    return False


def _cell_value(cell):
    """Value of an enrichment val() cell, or the raw value."""
    if isinstance(cell, dict) and "value" in cell:
        return cell.get("value")
    return cell


def _dig(block, *keys):
    cur = block
    for key in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def coverage_vector(v, now=None, enrich=None, event=None):
    """Q15: coverage vector plus plain tier replaces the data score
    headline. Quality is capped when core inputs are missing.

    The vector reads the fixture enrichment record and the
    event packet, not only verdict fields: a rich Premier
    League fixture carries xG, Elo, injuries, weather and
    previews in enrichment_v2.json, and reading the verdict
    alone printed every card as thin with an empty vector."""
    # Non-dict row fails closed through _row, lane 5821.
    v = _row(v)
    enrich = enrich if isinstance(enrich, dict) else (
        v.get("enrichment") if isinstance(v.get("enrichment"), dict)
        else {})
    inner = enrich.get("enrichment") \
        if isinstance(enrich.get("enrichment"), dict) else {}
    ext = (event or {}).get("external") \
        if isinstance(event, dict) else {}
    ext = ext if isinstance(ext, dict) else {}
    xg_kind = _text(v.get("xg_kind") or "").strip().lower()
    xg = xg_kind in ("real", "measured", "proxy", "proxy_shots",
                     "shots-proxy", "mirrored", "copied") \
        and _text(v.get("xg_source") or "").lower() != "apwin"
    if not xg and isinstance(v.get("xg"), dict):
        block = v["xg"]
        xg = _num(block.get("home")) is not None \
            and _num(block.get("away")) is not None \
            and "apwin" not in _text(block.get("source") or "").lower()
    if not xg:
        # Enrichment attacking xG (FotMob val cells, both sides)
        # or the event packet FotMob block.
        xg = all(_num(_cell_value(_dig(
            inner, "attacking", side, "xg"))) is not None
            for side in ("home", "away")) or all(
            _num(_dig(ext, "fotmob", "xg_" + side, "xg"))
            is not None for side in ("home", "away"))
    nested = {}
    for holder in (v.get("one_engine"), v.get("coverage"),
                   v.get("enrichment")):
        if isinstance(holder, dict):
            nested.update(holder)
            cov = holder.get("coverage")
            if isinstance(cov, dict):
                nested.update(cov)
    elo_home = _present(
        v.get("elo_home"), nested.get("elo_home"),
        _cell_value(_dig(inner, "elo", "home")),
        _dig(ext, "elo", "home", "elo"))
    elo_away = _present(
        v.get("elo_away"), nested.get("elo_away"),
        _cell_value(_dig(inner, "elo", "away")),
        _dig(ext, "elo", "away", "elo"))
    if (_num(v.get("elo_w")) or 0) > 0 or \
            (_num(nested.get("elo_w")) or 0) > 0:
        elo_home = elo_away = True
    if isinstance(v.get("elo"), dict):
        elo_home = elo_home or _present(
            _cell_value(v["elo"].get("home")))
        elo_away = elo_away or _present(
            _cell_value(v["elo"].get("away")))
    elif _present(v.get("elo")):
        elo_home = elo_away = True
    availability = _present(
        v.get("availability"), v.get("injuries"), v.get("lineups"),
        nested.get("availability"), nested.get("injuries"),
        nested.get("lineups")) \
        or any(_present(_cell_value(_dig(
            inner, "squad_availability", side, key)))
            for side in ("home", "away")
            for key in ("confirmed_injuries_fotmob",
                        "confirmed_injuries", "injuries",
                        "lineups", "availability"))
    weather = _present(
        v.get("weather"), nested.get("weather"),
        _cell_value(_dig(inner, "match_context", "weather")),
        _dig(ext, "weather", "value"))
    news_block = enrich.get("news") \
        if isinstance(enrich.get("news"), dict) else {}
    news_rows = sum(
        len(_dig(news_block, side, "rows") or [])
        for side in ("home", "away")
        if isinstance(_dig(news_block, side, "rows"), list))
    previews = _num(enrich.get("previews_found"))
    if previews is None:
        previews = _num(v.get("previews_found"))
    news = (_num(v.get("news_rows_verified")) or 0) > 0 \
        or _present(v.get("news"), nested.get("news")) \
        or news_rows > 0 \
        or (previews or 0) > 0 \
        or _present(enrich.get("previews"))
    vector = {
        "xG": "present" if xg else "missing",
        "Elo": "present" if elo_home and elo_away else "missing",
        "availability": "present" if availability else "missing",
        "weather": "present" if weather else "missing",
        "news": "present" if news else "missing",
        "odds age": "present" if _age_minutes(v, now) is not None
                    or v.get("odds_retrieved_at") else "missing",
    }
    present = sum(1 for s in vector.values() if s == "present")
    core_missing = [k for k in ("xG", "Elo") if vector[k] == "missing"]
    score = next((_num(v.get(key)) for key in (
        "data_score_published", "story_data_100", "data_100",
        "data_score") if _num(v.get(key)) is not None), None)
    if score is None and isinstance(v.get("score_breakdown"), dict):
        score = _num(v["score_breakdown"].get("data"))
    components = v.get("story_data_score_components") or {}
    rich_total = _num(sum(
        _num(components.get(k)) or 0
        for k in ("last5", "h2h", "stats", "venue",
                  "corners_rates"))) \
        if isinstance(components, dict) else None
    rich_stats = rich_total is not None and rich_total >= 40
    if present >= 5 and not core_missing:
        tier = "full"
    elif present >= 3 and len(core_missing) < 2:
        tier = "partial"
    elif score is not None and score >= 55 and rich_stats:
        # Rich form, head to head, venue and corners data is
        # not thin merely because xG and Elo were not stamped
        # on the verdict (20 Dec rich fixture read thin). A
        # preview count alone never lifts a thin fixture: the
        # statistics themselves must be rich.
        tier = "partial"
    else:
        tier = "thin"
    cap = 100.0 if not core_missing else (
        65.0 if len(core_missing) == 1 or tier == "partial"
        else THIN_QUALITY_CAP)
    capped = min(score, cap) if score is not None else None
    labels = {"xG": "expected goals data", "Elo": "team strength ratings",
              "availability": "availability", "weather": "weather",
              "news": "news", "odds age": "price age"}
    text = ("Data coverage: %s (%s). Quality %s%s."
            % (tier,
               ", ".join("%s %s" % (labels.get(k, k), v)
                         for k, v in vector.items()),
               ("%.0f" % capped) if capped is not None else "not recorded",
               " (capped: core input missing)" if capped is not None
               and score is not None and capped < score else ""))
    return {"vector": vector, "tier": tier, "present": present,
            "core_missing": core_missing, "quality": score,
            "capped_quality": capped, "text": text}


def is_thin_tier(v, now=None, enrich=None, event=None):
    """Thin-data rule mapped to the tier (Q15): the old score<40
    rule and the tier agree on thin, either one flags it."""
    # Non-dict row fails closed through _row, lane 5821.
    v = _row(v)
    if v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        return True
    cov = coverage_vector(v, now, enrich=enrich, event=event)
    return cov["tier"] == "thin" and (
        cov["capped_quality"] is None
        or cov["capped_quality"] <= THIN_QUALITY_CAP)


def coverage_counts(verdicts, now=None, enrichment=None,
                    events=None):
    """Dashboard counts from the same feature table as the cards.
    enrichment and events map eventId to the fixture record, the
    same records the cards read, so counts and cards agree."""
    vs = [v for v in _rows(verdicts) if isinstance(v, dict)]
    # Non-dict mappings fail closed through _mapping,
    # lane 5835.
    enrichment = _mapping(enrichment)
    events = _mapping(events)
    tiers = {"full": 0, "partial": 0, "thin": 0}
    present = {}
    for v in vs:
        cov = coverage_vector(
            v, now,
            enrich=_map_get(enrichment, v.get("eventId")),
            event=_map_get(events, v.get("eventId")))
        tiers[cov["tier"]] += 1
        for key, state in cov["vector"].items():
            present[key] = present.get(key, 0) \
                + (1 if state == "present" else 0)
    return {"fixtures": len(vs), "tiers": tiers, "present": present}


def story_conflict_line(v):
    """Q16 conflict line, one rule with the slip pool: story
    disagreement is a ranking penalty, never a fence the pool
    does not apply. The line names the rule that chose the
    printed leg and both audit labels. The story pick shows
    only when it passes the slip gates."""
    # Non-dict row fails closed through _row, lane 5821.
    v = _row(v)
    if "story_unaligned" not in _labels(v) \
            and not v.get("story_unaligned"):
        return ""
    # Printed conflict text capped, lane 5870.
    rule = _text(v.get("selection_rule")
                 or v.get("decision_reason"),
                 _STAMP_TEXT_CAP) \
        or "engine ranking chose the printed leg"
    audit = _text(_audit_label(v), _STAMP_TEXT_CAP) \
        or "not recorded"
    # Verifier label padding and invisible characters
    # stripped before the cap, lane 5888 and lane
    # 5900, the same reading as the audit label.
    verifier_raw = v.get("verifier_label") \
        or v.get("audit_label")
    verifier = _text(
        _strip_invisible_label(verifier_raw).strip()
        if isinstance(verifier_raw, str) else verifier_raw,
        _STAMP_TEXT_CAP) or "not recorded"
    parts = ["Story conflict (story_unaligned): ranking penalty, "
             "cleaner legs rank first. Rule that chose the printed leg: "
             "%s. Evidence audit: %s. Verifier label: %s."
             % (rule, audit, verifier)]
    sp = v.get("story_pick")
    if isinstance(sp, dict) and sp.get("market") \
            and (sp.get("slip_eligible") is True
                 or sp.get("gate_pass") is True):
        parts.append("Story pick (passes slip gates): %s %s."
                     % (_market_name(sp.get("market"),
                                             sp.get("specifier")),
                        _text(sp.get("outcome") or "",
                              _STAMP_TEXT_CAP)))
    return " ".join(parts)


_RATIONALE_TEXT_CAP = 2000


def scrub_rationale(text):
    """Drop stored doctrine or Assigned-market sentences at render
    time, so an unregenerated rationale cannot print old claims.
    Printed rationale is capped, lane 5879: an oversized
    recorded rationale never prints whole, while an honest
    plain reason under the cap reads exactly as before."""
    if not text:
        return ""
    keep = []
    for sentence in _text(text, _RATIONALE_TEXT_CAP) \
            .replace("\n", " ").split(". "):
        low = sentence.lower()
        if "every-fixture doctrine" in low or "assigned market" in low \
                or "every fixture" in low and "doctrine" in low:
            continue
        keep.append(sentence)
    text = ". ".join(keep).strip()
    for old, new in (
            ("Bookie Nigeria", "the bookmaker"),
            ("de-vigged", "fair price"),
            ("gismo season data", "season data"),
            ("sportradar gismo", "season data source"),
            ("xG", "expected goals data")):
        text = text.replace(old, new)
    return text[:_RATIONALE_TEXT_CAP]


def _fmt_signed(value):
    num = _num(value)
    return "%+.1f" % num if num is not None else "n/a"


def card_text(v, booking_time=None):
    """The printed card line as plain text. build_report renders
    this exact string as the market line, and structured board
    data copies it, so a checker never scrapes HTML."""
    # Non-dict row fails closed through _row, lane 5805.
    v = _row(v)
    label = pick_label(v, booking_time)
    if v.get("verdict") != "SELECTION":
        reason = no_bet_reason(v, booking_time)
        return "No bet (%s): %s." % (reason["code"], reason["text"])
    ev = headline_ev(v)
    push = _num(v.get("p_push_pct")) or 0.0
    split = ""
    if push > 0:
        win = _num(v.get("p_win_pct"))
        if win is None:
            win = _num(v.get("confidence")) or 0.0
        lose = _num(v.get("p_lose_pct"))
        if lose is None:
            lose = max(0.0, 100.0 - win - push)
        split = " (win %.1f%%, push %.1f%%, lose %.1f%%)" % (
            win, push, lose)
    implied = _num(v.get("implied_prob"))
    lb = _num(v.get("lb_ev"))
    # Peter discarded the clean floor as a fence on 24 Dec 2026.
    # The card stays slip-eligible below the floor, and the
    # printed label carries the literal words negative lb_ev
    # with the ranking penalty named, on this surface too. The
    # label judges the printed lb_ev: missing counts as below.
    try:
        import leg_parity as _lp
        below_floor = _lp.below_clean_floor(v)
        penalty_pts = _lp.clean_floor_penalty_pts(v)
    except Exception:  # noqa: BLE001 - label from printed value
        below_floor = lb is None or lb < -0.218
        penalty_pts = 25.0 if lb is None else max(
            0.0, (-0.218 - lb) * 100.0)
    # Penalty read back through _num, lane 5841: finite
    # lb_ev arithmetic can overflow to infinity, and an
    # overflowed penalty reads as not recorded, never
    # prints inf points.
    penalty_num = _num(penalty_pts)
    if below_floor and penalty_num is not None:
        floor_note = (
            " Below the former clean floor (cautious value "
            "margin below minus 21.8 points per 100 staked, "
            "or cautious value margin missing), labelled "
            "with a ranking penalty of %.1f points, no edge "
            "claimed." % penalty_num)
    elif below_floor:
        floor_note = (
            " Below the former clean floor (cautious value "
            "margin below minus 21.8 points per 100 staked, "
            "or cautious value margin missing), labelled "
            "with a ranking penalty not recorded, no edge "
            "claimed.")
    else:
        floor_note = ""
    audit_note = ""
    # Lane 5758: stale judged through audit_stale, the one
    # definition audit_blocked uses, before the signed
    # branches below, so every stale spelling prints the
    # watchlist line and a hostile stale value cannot split
    # the card from the gate.
    if audit_stale(v):
        audit_note = (" Evidence audit is stale for the final "
                      "pick and odds, so this pick is watchlist "
                      "until a fresh exact audit passes.")
    elif accepted_audit_label(v) == "NOT_SUPPORTED" \
            and arbiter_final(v):
        audit_note = (" The evidence check did not support this "
                      "pick. Arbiter signed it as the final "
                      "selection, so that label ranks it behind "
                      "cleaner legs and it stays in slips.")
    elif accepted_audit_label(v) == "UNVERIFIABLE" \
            and arbiter_final(v) and _is_corners(v):
        # Lane 5728: same scope as audit_blocked. On the exact
        # signed corners final UNVERIFIABLE is printed ranking
        # evidence, never an analysis only fence, so the card
        # line cannot contradict the Slip-eligible label.
        audit_note = (" The evidence check could not verify "
                      "this pick. Arbiter signed it as the final "
                      "selection, so that label is printed "
                      "ranking evidence and does not fence it.")
    elif accepted_audit_label(v) in (
            "NOT_SUPPORTED", "UNVERIFIABLE"):
        audit_note = (" The evidence check did not support this "
                      "pick, so it is analysis only and not in slips.")
    return ("%s: %s%s: %s at %s odds. Estimated chance %s%%%s. "
            "Fair chance from the price %s. Price margin %s. "
            "Value margin %s points per 100 staked (%s). "
            "Cautious value margin %s."
            % (label, _market_name(v.get("market"),
                                           v.get("specifier")),
               " (%s)" % _text(v["specifier"], _STAMP_TEXT_CAP)
               if v.get("specifier")
               and not ("X.5" in _text(v.get("market") or "")
                        and "total=" in _text(v.get("specifier")))
               else "",
               _text(v.get("outcome") or "", _STAMP_TEXT_CAP),
               ("%.2f" % v["odds"]) if _num(v.get("odds"))
               else "Not publicly available",
               _num(v.get("confidence"))
               if _num(v.get("confidence")) is not None
               else "Not publicly available", split,
               ("%.1f%%" % implied) if implied is not None
               else "Not publicly available",
               _fmt_signed(v.get("value_edge")), _fmt_signed(ev),
               value_wording(ev),
               _fmt_signed(lb * 100.0 if lb is not None else None))
            + floor_note
            + audit_note
            + (" Why it is analysis only: %s."
               % watchlist_reason(v, booking_time)
               if label == "Analysis pick (watchlist)" else ""))


def card_headline(v, booking_time=None):
    """Short first-view pick line. Full numbers stay in card_text
    for structured data and audit detail, not repeated in bold."""
    # Non-dict row fails closed through _row, lane 5805.
    v = _row(v)
    if v.get("verdict") != "SELECTION":
        return card_text(v, booking_time)
    odds = _num(v.get("odds"))
    chance = _num(v.get("confidence"))
    return ("%s%s: %s at %s odds. Estimated chance %s."
            % (_market_name(v.get("market"),
                                    v.get("specifier")) or "Pick",
               " (%s)" % _text(v["specifier"], _STAMP_TEXT_CAP)
               if v.get("specifier")
               and not ("X.5" in _text(v.get("market") or "")
                        and "total=" in _text(v.get("specifier")))
               else "",
               _text(v.get("outcome") or "", _STAMP_TEXT_CAP),
               ("%.2f" % odds) if odds else "Not publicly available",
               ("%.1f%%" % chance) if chance is not None
               else "Not publicly available"))


def board_data(verdicts, build_time, delivery_time=None,
               cutoff_time=None, scored_days=None, sample_size=None,
               enrichment=None, events=None):
    """Structured board data beside the HTML (checker wiring).

    Percent fields stay percent in *_pct names and are divided by
    100 only into *_fraction names, stated here, never silently.
    Printed values (label, card text, headline EV) are copied from
    the same helpers the card renders.
    """
    # Non-dict mappings fail closed through _mapping,
    # lane 5835.
    enrichment = _mapping(enrichment)
    events = _mapping(events)
    cards = []
    for v in _rows(verdicts):
        if not isinstance(v, dict):
            continue
        cov = coverage_vector(
            v, build_time,
            enrich=_map_get(enrichment, v.get("eventId")),
            event=_map_get(events, v.get("eventId")))
        state = audit_state(v)
        ev = headline_ev(v)
        conf = _num(v.get("confidence"))
        # Signed rows print the card pair from the claimed
        # probability object only. Missing or invalid claim prints
        # a null pair plus status. Verdict confidence never fills it.
        _stamp = v.get("arbiter") if isinstance(
            v.get("arbiter"), dict) else {}
        _claimed_obj = v.get("claimed_probability") or (
            None if claimed_probability.stale_reason_label(
                v.get("claimed_probability_stale_reason"))
            is not None
            else _stamp.get("claimed_probability"))
        _signed = bool(v.get("arbiter_final")
                       or _stamp.get("final_pick")
                       or _claimed_obj is not None)
        _pair = None
        if _signed:
            _card_row = {
                "event_id": v.get("eventId") or v.get("event_id"),
                "market": v.get("market"),
                "outcome": v.get("outcome"),
                "chosen_engine": _stamp.get("chosen_engine")
                or v.get("chosen_engine"),
                "claimed_probability": _claimed_obj,
                "claimed_probability_stale_reason":
                    v.get("claimed_probability_stale_reason"),
            }
            if "specifier" in v:
                _card_row["specifier"] = v.get("specifier")
            _pair = claimed_probability.card_pair(_card_row)
        reason = (no_bet_reason(v, build_time)
                  if v.get("verdict") != "SELECTION" else None)
        # Identity and label stamps read through _stamp_scalar,
        # lane 5848: a huge integer identity value reads
        # as not recorded, so the board data surface stays
        # serialisable. Honest scalars stamp exactly.
        cards.append({
            "fixture_id": _stamp_scalar(v.get("eventId")),
            "home": _stamp_scalar(v.get("home")),
            "away": _stamp_scalar(v.get("away")),
            "kickoff": _stamp_scalar(v.get("kickoff_wat")
                              or v.get("kickoff")),
            "verdict": _stamp_scalar(v.get("verdict")),
            "market": _stamp_scalar(v.get("market")),
            "specifier": _stamp_scalar(v.get("specifier")) or "",
            "outcome": _stamp_scalar(v.get("outcome")),
            "odds": _num(v.get("odds")),
            "thin_data": bool(v.get("thin_data")),
            "verdict_data_tier": _stamp_scalar(v.get("data_tier")),
            "headline_market": _stamp_scalar(v.get("headline_market")
                                      or v.get("market")),
            "headline_outcome": _stamp_scalar(v.get("headline_outcome")
                                       or v.get("outcome")),
            "headline_divergence": _stamp_scalar(
                v.get("headline_divergence")),
            "ranking_labels": ranking_labels(v),
            "arbiter_final": arbiter_final(v),
            "card_label": pick_label(v, build_time),
            "card_text": card_text(v, build_time),
            "coverage_vector": cov["vector"],
            "coverage_tier": cov["tier"],
            "data_tier": _stamp_scalar(v.get("data_tier")) or cov["tier"],
            "reason_code": reason["code"] if reason else None,
            "slip_eligible": gate_pass(v, build_time),
            "audit_label": state["label"],
            "audit_stale": state["stale"],
            "watchlist_reason": watchlist_reason(v, build_time)
            or None,
            "started": started(v, build_time),
            "story_status": ("story_unaligned"
                             if "story_unaligned" in _labels(v)
                             else "story_aligned"),
            "conflict_note": story_conflict_line(v) or None,
            "headline_ev_pts": ev,
            "headline_ev_fraction": (_num(ev / 100.0)
                                     if ev is not None else None),
            "confidence_pct": (_num(_pair["confidence_pct"]) if _pair
                               else conf),
            "confidence_fraction": (
                _num(_pair["confidence_fraction"]) if _pair
                else (_num(conf / 100.0)
                      if conf is not None else None)),
            "claimed_probability_status": (
                _stamp_scalar(_pair["claimed_probability_status"]) if _pair
                else "not_signed"),
            "claimed_probability_reason": (
                _stamp_scalar(_pair["claimed_probability_reason"]) if _pair else None),
            "claimed_probability_scale": (
                _stamp_scalar(_pair["claimed_probability_scale"]) if _pair else None),
            "claimed_probability_basis": (
                _stamp_scalar(_pair["claimed_probability_basis"]) if _pair else None),
            "claimed_probability_source": (
                _stamp_scalar(_pair["claimed_probability_source"]) if _pair else None),
            "claimed_probability_sha256": (
                _stamp_scalar(_pair["claimed_probability_sha256"]) if _pair else None),
            "odds_age_hours": (
                round(_age_minutes(v, build_time) / 60.0, 3)
                if _age_minutes(v, build_time) is not None else None),
        })
    counts = {"fixtures": len(cards),
              "slip_eligible": sum(1 for c in cards
                                   if c["card_label"] == "Slip-eligible"),
              "watchlist": sum(1 for c in cards if c["card_label"]
                               == "Analysis pick (watchlist)"),
              "no_bets": sum(1 for c in cards
                             if c["card_label"] == "No bet"),
              "started": sum(1 for c in cards if c["card_label"]
                             == "Started, not bookable")}
    assert counts["slip_eligible"] + counts["watchlist"] \
        + counts["no_bets"] + counts["started"] == counts["fixtures"], \
        "dashboard counts do not sum to fixtures: %r" % counts
    rows = [v for v in _rows(verdicts) if isinstance(v, dict)]
    reconciliation = {
        "fixtures": len(rows),
        "selections": sum(1 for v in rows
                          if v.get("verdict") == "SELECTION"),
        "no_bets": sum(1 for v in rows
                       if v.get("verdict") != "SELECTION"),
        "arbiter_finals": sum(1 for c in cards
                              if c["arbiter_final"]),
        "slip_eligible": counts["slip_eligible"],
        "watchlist": counts["watchlist"],
        "started": counts["started"],
        "thin_mismatches": sum(
            1 for v in rows
            if isinstance(v.get("thin_data"), bool)
            and v.get("data_tier") in ("thin", "full")
            and bool(v["thin_data"]) != (v["data_tier"] == "thin")),
        "headline_divergences": sum(
            1 for c in cards if c["headline_divergence"]),
        "unstamped_eligibility": sum(
            1 for v in rows
            if not isinstance(v.get("slip_eligible"), bool)),
    }
    assert reconciliation["selections"] \
        + reconciliation["no_bets"] == reconciliation["fixtures"], \
        "selection and No bet counts do not sum to fixtures: %r" \
        % reconciliation
    return {
        "header": {
            # Header times capped, lane 5879: an
            # oversized recorded time never stamps whole.
            "build_time": _text(build_time, _STAMP_TEXT_CAP)
                          or "not recorded",
            "delivery_time": (_text(delivery_time,
                                    _STAMP_TEXT_CAP) or None)
                             if delivery_time else None,
            "cutoff_time": (_text(cutoff_time,
                                  _STAMP_TEXT_CAP) or None)
                           if cutoff_time else None,
            "bookable_rule": "kickoff more than %d minutes after "
                             "booking" % BOOKABLE_BUFFER_MINUTES,
            "scored_days": _count(scored_days),
            "sample_size": _count(sample_size),
            "counts": counts,
            "reconciliation": reconciliation,
            "odds_age": odds_age_stats(verdicts, build_time),
        },
        "cards": cards,
    }


def excluded_reconciliation(fixtures, verdicts, excluded=None):
    """Listed fixtures must equal reported plus named excluded.

    No fixture may vanish between fixtures.json and the board.
    Excluded rows carry identity and reason; a listed fixture
    with neither verdict nor exclusion is unexplained and fails.
    """
    listed = [f for f in _rows(fixtures)
              if isinstance(f, dict)]
    verdict_ids = {v.get("eventId") for v in _rows(verdicts)
                   if isinstance(v, dict)
                   and _hashable(v.get("eventId"))}
    rows = []
    if isinstance(excluded, dict):
        excluded = excluded.get("excluded")
    for row in _rows(excluded):
        if isinstance(row, dict) and row.get("eventId") \
                and _hashable(row.get("eventId")):
            rows.append(row)
    excluded_ids = {r.get("eventId") for r in rows}
    listed_ids = [f.get("eventId") for f in listed]
    unexplained = [f for f in listed
                   if not _hashable(f.get("eventId"))
                   or (f.get("eventId") not in verdict_ids
                       and f.get("eventId") not in excluded_ids)]
    # Derive named rows for phantom ids even on old run folders
    # with no excluded file, so the surface never hides them.
    derived = []
    for f in unexplained:
        eid = _text(f.get("eventId") or "", _STAMP_TEXT_CAP)
        if eid.startswith("sr:match:11111111"):
            derived.append({
                "eventId": eid, "home": _stamp_scalar(f.get("home")),
                "away": _stamp_scalar(f.get("away")),
                "league": _stamp_scalar(f.get("league")),
                "ko": _stamp_scalar(f.get("ko")
                             or f.get("kickoff_wat")),
                "reason": "phantom_11111111",
                "reason_text": "placeholder event id with no "
                               "Sportradar record; excluded from "
                               "analysis and slips, listed here"})
    if derived:
        rows.extend(derived)
        excluded_ids.update(r["eventId"] for r in derived)
        # Unhashable listed id stays unexplained, lane 5838:
        # the membership test itself must not raise when a
        # derived placeholder row stands beside it.
        unexplained = [f for f in unexplained
                       if not _hashable(f.get("eventId"))
                       or f.get("eventId") not in excluded_ids]
    # Listed ids read through the hashable guard before
    # every set membership, lane 5838.
    reported = len([i for i in listed_ids
                    if _hashable(i) and i in verdict_ids])
    # Caller excluded rows and unexplained fixture rows
    # stamp through the bounded record guard, lane 5861,
    # so a huge integer identity reads as not recorded
    # and the surface stays serialisable.
    return {"listed": len(listed_ids),
            "reported": reported,
            "excluded": [_stamp_record(row) for row in rows],
            "excluded_count": len(rows),
            "unexplained": [_stamp_record(row)
                            for row in unexplained],
            "ok": not unexplained
            and len(listed_ids) == reported + len(rows)}
