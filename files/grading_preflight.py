#!/usr/bin/env python3
"""Grading preflight before booking or delivery (lane 115).

Every selected pick and every slip leg is resolved through the
grading adapter before a board can book. The check answers one
question only: when the result arrives, will scoring know how to
grade this exact market, specifier and outcome?

Three answers are possible. A gradeable pick has a proven grading
rule. A known not gradeable pick has a rule that refuses by name
because the result feed carries no basis for it, so the pick stays
selected and carries a printed missing-basis label. An unmapped
shape has no grading rule at all, which is a hard incident: booking
and delivery stop, and the signed pick is never dropped, swapped or
rewritten to make the board pass. The Arbiter final stays exactly
as signed while the missing rule is proven and added.

Resolution probes the adapter with one complete synthetic result
row. The probe result is never published and never claims a win or
a loss. It exists only so the adapter itself, not a copied list of
market names, decides whether a rule exists and whether that rule
refuses for a named missing basis.
"""
import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grading  # noqa: E402

# One synthetic result for resolution only, carrying only fields
# the live result feed can actually carry. Full-time counts, the
# half-time score, and the yellow and red card split are present.
# First-half corner and card counts are deliberately absent,
# because the feed never carries first-half count splits, so a
# half count market must refuse here with that missing basis named
# instead of passing as gradeable and refusing after the match.
# The score itself is meaningless here and is never published.
_PROBE_RESULT = {
    "home_score": 2,
    "away_score": 1,
    "ht_home": 1,
    "ht_away": 0,
    "source": "grading preflight resolution probe",
    "counts": {
        "corners": {"home": 6, "away": 4},
        "sot": {"home": 5, "away": 3},
        "shots": {"home": 12, "away": 9},
        "fouls": {"home": 11, "away": 13},
        "offsides": {"home": 2, "away": 1},
        "cards": {
            "home": 3, "away": 2,
            "yellow": {"home": 2, "away": 1},
            "red": {"home": 1, "away": 1},
        },
    },
}

# Adapter reasons are written for scoring logs and carry short field
# names. Reader-facing labels spell those names out in full words.
_FULL_WORDS = (
    (r"\b1X2\b", "match result"),
    (r"\bDC\b", "double chance"),
    (r"\bDNB\b", "draw no bet"),
    (r"\bAH\b", "Asian handicap"),
    (r"\bBTTS\b", "both teams to score"),
    (r"\bGG/NG\b", "both teams to score"),
    (r"\bHT/FT\b", "half time and full time"),
    (r"\bHT\b", "half time"),
    (r"\bFT\b", "full time"),
    (r"\bspec\b", "specifier"),
    (r"\bnot_gradeable\b", "not gradeable"),
    (r"\(D-12\)", "(decision twelve)"),
    (r"\bD-12\b", "decision twelve"),
    (r"\bhcp\b", "handicap"),
    (r"\bET\b", "extra time"),
    (r"\bprops\b", "propositions"),
    (r"\bprop\b", "proposition"),
    (r"\bGG\b", "both teams to score"),
    (r"\b1H\b", "first half"),
    (r"\b2H\b", "second half"),
    (r"\bSOT\b", "shots on target"),
    (r"\bsot\b", "shots on target"),
)


def _full_words(text):
    out = str(text or "")
    for pattern, words in _FULL_WORDS:
        out = re.sub(pattern, words, out)
    return out


# Reader-facing echoes are bounded. A lawful short value echoes
# exactly as before. A huge value echoes its first 200 characters
# with the full length named, so one forged record cannot turn the
# preflight report or a validator fail line into a huge echo. The
# signed pick itself is never changed by this bounding.
_ECHO_LIMIT = 200

# Assessed row count is bounded. A lawful board carries hundreds of
# fixtures and at most fifty legs per slip, so ten thousand assessed
# instances is far above any lawful board. Past the bound the board
# record is malformed or hostile: assessment stops, one hard
# incident row names the row limit, and booking blocks. Rows are
# never silently truncated to make a board pass.
MAX_ASSESSED_INSTANCES = 10000


def _named_size(value):
    """Name a huge or container value by type and size.

    Turning a huge integer into text raises ValueError past the
    interpreter digit limit, and turning huge bytes into text
    copies the whole forged value into the report. Naming the
    type and the bit length, byte length, or item count avoids
    both. A lawful short value returns None here and echoes
    exactly as before.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value.bit_length() > 664:
        return "<integer with %d bits, echo bounded>" % (
            value.bit_length())
    if isinstance(value, (bytes, bytearray)) \
            and len(value) > _ECHO_LIMIT:
        return "<%s with %d bytes, echo bounded>" % (
            type(value).__name__, len(value))
    if isinstance(value, (list, tuple, dict, set, frozenset)):
        return "<%s with %d items, echo bounded>" % (
            type(value).__name__, len(value))
    return None


def _echo(value):
    """Bounded repr for a value named inside a label."""
    if isinstance(value, str):
        if len(value) <= _ECHO_LIMIT:
            return repr(value)
        return "%r (full length %d characters, echo bounded)" % (
            value[:_ECHO_LIMIT], len(value))
    named = _named_size(value)
    if named is not None:
        return named
    try:
        text = repr(value)
    except Exception:
        return "<%s, echo bounded>" % type(value).__name__
    if len(text) <= _ECHO_LIMIT:
        return text
    return "%s (full length %d characters, echo bounded)" % (
        text[:_ECHO_LIMIT], len(text))


def _echo_plain(value):
    """Bounded plain text for a value named inside a label."""
    if isinstance(value, str):
        text = value
    else:
        named = _named_size(value)
        if named is not None:
            return named
        try:
            text = str(value)
        except Exception:
            return "<%s, echo bounded>" % type(value).__name__
    if len(text) <= _ECHO_LIMIT:
        return text
    return "%s (full length %d characters, echo bounded)" % (
        text[:_ECHO_LIMIT], len(text))


def _bound_reason(text):
    """Bound an adapter reason that may carry a forged field."""
    if not isinstance(text, (str, BaseException)):
        text = _echo_plain(text)
    try:
        out = _full_words(text)
    except Exception:
        out = type(text).__name__
    if len(out) <= 1000:
        return out
    return "%s (full length %d characters, echo bounded)" % (
        out[:1000], len(out))


def _sort_key(value):
    """Sort key for identity parts, never text of a huge value."""
    if isinstance(value, tuple):
        return tuple(_sort_key(item) for item in value)
    if isinstance(value, int) and not isinstance(value, bool) \
            and value.bit_length() > 664:
        return ("integer", value.bit_length(), hash(value))
    if isinstance(value, (bytes, bytearray)) \
            and len(value) > _ECHO_LIMIT:
        return ("bytes", len(value), hash(bytes(value)))
    return (type(value).__name__, _echo(value))


def _identity_value(value, depth=0):
    """Exact hashable identity for one pick field.

    Identity must stay exact so two distinct huge picks never
    merge into one row, and it must never turn a huge integer
    or a container holding one into text. Small scalars keep
    their old text identity, so a numeric specifier and its
    text form still read as the same pick.
    """
    if value is None:
        return ("none",)
    if value == "":
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int) and value.bit_length() <= 664:
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (bytes, bytearray)) \
            and len(value) <= _ECHO_LIMIT:
        return str(value)
    if isinstance(value, (list, tuple)) and depth < 8:
        return (type(value).__name__, tuple(
            _identity_value(item, depth + 1) for item in value))
    if isinstance(value, dict) and depth < 8:
        return ("dict", tuple(sorted(
            ((_identity_value(key, depth + 1),
              _identity_value(item, depth + 1))
             for key, item in value.items()),
            key=_sort_key)))
    if isinstance(value, (set, frozenset)) and depth < 8:
        return (type(value).__name__, tuple(sorted(
            (_identity_value(item, depth + 1) for item in value),
            key=_sort_key)))
    if isinstance(value, (int, bytes, bytearray)):
        return (type(value).__name__, bytes(value)
                if isinstance(value, bytearray) else value)
    return (type(value).__name__, _echo(value))


def _same_text(outer, signed):
    """Old text comparison, without converting a huge value."""
    def safe(value):
        return isinstance(value, (str, bool, float)) or (
            isinstance(value, int)
            and value.bit_length() <= 664) or (
            isinstance(value, (bytes, bytearray))
            and len(value) <= _ECHO_LIMIT)
    if safe(outer) and safe(signed):
        return str(outer) != str(signed)
    return _identity_value(outer) != _identity_value(signed)


def _raw_echo(row):
    """Bounded raw echo that keeps distinct huge legs distinct."""
    echo = _echo(row)
    if "echo bounded" not in echo:
        return echo
    if isinstance(row, str):
        digest = hashlib.sha256(row.encode(
            "utf-8", "surrogatepass")).hexdigest()[:16]
    elif isinstance(row, (bytes, bytearray)):
        digest = hashlib.sha256(bytes(row)).hexdigest()[:16]
    elif isinstance(row, int) and not isinstance(row, bool):
        size = (row.bit_length() + 8) // 8
        digest = hashlib.sha256(
            row.to_bytes(size, "big", signed=True)
        ).hexdigest()[:16]
    else:
        return echo
    return "%s fingerprint %s" % (echo, digest)


def _signed_record(row):
    """The signed pick record, plus any outer divergence wording.

    The Arbiter stamp stores the signed final under the Arbiter
    record, and some rows carry a top level final pick record.
    That nested record is the signed identity whenever it exists.
    Outer market, specifier and outcome fields never override it.
    When the outer fields diverge from the signed final, the
    divergence is named as a hard incident and the signed pick is
    still the pick that gets resolved, never the stale outer one.
    """
    nested = None
    arbiter = row.get("arbiter")
    if isinstance(arbiter, dict) \
            and isinstance(arbiter.get("final_pick"), dict):
        nested = arbiter["final_pick"]
    elif isinstance(row.get("final_pick"), dict):
        nested = row["final_pick"]
    if nested is None:
        return row, None
    diverged = []
    for field in ("market", "specifier", "outcome"):
        outer = row.get(field)
        signed = nested.get(field)
        if outer not in (None, "") and signed not in (None, "") \
                and _same_text(outer, signed):
            diverged.append(
                "%s outer %s against signed %s" % (
                    field, _echo(outer), _echo(signed)))
    if not diverged:
        return nested, None
    return nested, (
        "The outer pick fields diverge from the signed Arbiter "
        "final (%s), so the board record does not agree with "
        "itself about which pick was signed."
        % "; ".join(diverged))


def _normalise_pick(row):
    """One signed pick in the canonical shape scoring reads.

    Only the canonical fields scoring itself reads are copied:
    event identity, home, away, market, market family, market
    identity number, specifier, outcome and odds. Alias fields
    that scoring would ignore cannot make a record pass here.
    Identity is copied, never invented: a missing market or
    outcome stays missing and is judged as a malformed hard
    incident below. The second return value names any divergence
    between outer fields and the signed Arbiter final.
    """
    signed, divergence = _signed_record(row)
    pick = {
        "eventId": signed.get("eventId") or signed.get("event_id") or row.get("eventId") or row.get("event_id"),
        "home": signed.get("home") or row.get("home"),
        "away": signed.get("away") or row.get("away"),
        "market": signed.get("market") or row.get("market"),
        "market_family": signed.get("market_family") or row.get("market_family"),
        "market_id": signed.get("market_id") or row.get("market_id"),
        "outcome": signed.get("outcome") or row.get("outcome"),
        "specifier": signed.get("specifier") if signed.get("specifier") is not None else row.get("specifier"),
        "odds": signed.get("odds") or row.get("odds"),
    }
    return pick, divergence


def _identity(pick):
    return tuple(_identity_value(pick.get(field) or "")
                 for field in (
        "eventId", "market", "specifier", "outcome",
        "market_family", "raw"))


def _describe(pick):
    home = pick.get("home") or "home team not named"
    away = pick.get("away") or "away team not named"
    return (
        "%s against %s, event %s, market %s, specifier %s, "
        "outcome %s" % (
            _echo_plain(home), _echo_plain(away),
            _echo_plain(pick.get("eventId") or "not named"),
            _echo(pick.get("market")), _echo(pick.get("specifier")),
            _echo(pick.get("outcome"))))


def assess_pick(row, source="selection"):
    """Resolve one selected pick or slip leg through the adapter."""
    if not isinstance(row, dict):
        return {
            "status": "malformed_hard_incident",
            "grade_key": None,
            "missing_basis": None,
            "reason": "the selected leg is not a pick record",
            "label": (
                "Grading preflight hard incident in %s: the selected "
                "leg %s is not a pick record, so its market, "
                "specifier and outcome cannot be resolved before "
                "booking. The signed pick must not be dropped or "
                "changed to make the board pass."
                % (_echo_plain(source), _echo(row))),
            "pick": {"eventId": None, "market": None,
                     "specifier": None, "outcome": None,
                     "market_family": None, "raw": _raw_echo(row)},
            "sources": [source],
            "occurrences": 1,
        }
    pick, divergence = _normalise_pick(row)
    base = {"pick": pick, "sources": [source], "occurrences": 1}
    odds = pick.get("odds")
    odds_bad = odds is not None and (
        isinstance(odds, bool)
        or not isinstance(odds, (int, float))
        or odds != odds or odds in (float("inf"), float("-inf"))
        or odds <= 1.0)
    if not pick.get("market") or not pick.get("outcome") or odds_bad:
        defect = ("names no market or no outcome"
                  if not pick.get("market") or not pick.get("outcome")
                  else "carries odds %s that are not a real price "
                       "above one" % (_echo(odds),))
        return dict(
            base, status="malformed_hard_incident", grade_key=None,
            missing_basis=None,
            reason="the selected pick record %s" % defect,
            label=(
                "Grading preflight hard incident: %s %s, so the "
                "pick record must be repaired at cause before "
                "booking. The signed pick must not be dropped or "
                "changed to make the board pass."
                % (_describe(pick), defect)))
    grade_key = None
    try:
        grade_key = grading.market_grade_key(pick)
        result = grading.grade_goat_pick(
            pick, copy.deepcopy(_PROBE_RESULT))
    except grading.NoGradingRuleError as error:
        return dict(
            base, status="unmapped_hard_incident", grade_key=None,
            missing_basis=None, reason=_bound_reason(error),
            label=(
                "Grading preflight hard incident: %s has no grading "
                "rule, so scoring would stop after the match. "
                "Booking and delivery must stop until the market "
                "meaning is proven and a grading rule is added. "
                "The signed pick must not be dropped, swapped or "
                "changed to make the board pass.%s Adapter reason: %s"
                % (_describe(pick),
                   (" " + divergence) if divergence else "",
                   _bound_reason(error))))
    except Exception as error:  # fail closed, never guess
        return dict(
            base, status="malformed_hard_incident",
            grade_key=grade_key, missing_basis=None,
            reason=_bound_reason(
                "%s: %s" % (type(error).__name__, error)),
            label=(
                "Grading preflight hard incident: %s could not be "
                "resolved through the grading adapter (%s). Booking "
                "and delivery must stop until the pick record is "
                "repaired at cause. The signed pick must not be "
                "dropped or changed to make the board pass."
                % (_describe(pick),
                   _bound_reason(
                       "%s: %s" % (type(error).__name__, error)))))
    if result.get("outcome") == "not_gradeable":
        basis = _bound_reason(
            result.get("reason") or "the result feed carries no basis")
        kind = result.get("refusal_kind") or grading.refusal_kind(
            result.get("reason"))
        if kind != "known_missing_basis" or divergence:
            return dict(
                base, status="malformed_hard_incident",
                grade_key=grade_key, missing_basis=None, reason=basis,
                label=(
                    "Grading preflight hard incident: %s carries a "
                    "malformed pick record that the grading adapter "
                    "refuses (%s). Booking and delivery must stop "
                    "until the record is repaired at cause. The "
                    "signed pick must not be dropped or changed to "
                    "make the board pass.%s"
                    % (_describe(pick), basis,
                       (" " + divergence) if divergence else "")))
        return dict(
            base, status="known_not_gradeable", grade_key=grade_key,
            missing_basis=basis, reason=basis,
            label=(
                "Grading preflight known not gradeable: %s stays "
                "selected exactly as signed, and the missing basis "
                "is named here so scoring never guesses it later. "
                "Missing basis: %s." % (_describe(pick), basis)))
    if divergence:
        return dict(
            base, status="malformed_hard_incident",
            grade_key=grade_key, missing_basis=None,
            reason=divergence,
            label=(
                "Grading preflight hard incident: %s resolves "
                "through grading rule %s, but the pick record "
                "must be repaired at cause before booking. %s "
                "The signed pick must not be dropped or changed "
                "to make the board pass."
                % (_describe(pick), _echo_plain(grade_key), divergence)))
    return dict(
        base, status="gradeable", grade_key=grade_key,
        missing_basis=None, reason=None,
        label=(
            "Grading preflight gradeable: %s resolves through "
            "grading rule %s before booking."
            % (_describe(pick), _echo_plain(grade_key))))


def _verdict_rows(verdicts):
    """(rows, container defect) for the verdicts input.

    A present verdicts input that is not a list of records, or a
    record holding no verdict list, is a malformed container
    defect. It must never read as zero selected picks assessed
    cleanly. No verdicts input at all is the empty board shape.
    """
    if verdicts is None:
        return [], None
    if isinstance(verdicts, dict):
        for name in ("verdicts", "cards"):
            if name in verdicts:
                if isinstance(verdicts[name], list):
                    return verdicts[name], None
                return [], ("the verdicts record field %r is not a "
                            "list of verdict records" % name)
        return [], ("the verdicts record carries no verdict list "
                    "or card list")
    if isinstance(verdicts, list):
        return verdicts, None
    return [], "the verdicts input is not a list of verdict records"


# Source name for the one signal that the slip entry scan passed
# the row bound. assess_board turns it into the row limit hard
# incident. No lawful slip source can carry this name, because
# lawful sources are "slip:" plus a category name, "malformed
# slip entry", or "slips file".
_ROW_LIMIT_SOURCE = "row limit"


def _slip_leg_rows(slips):
    """Yield (source name, leg) for every slip leg instance.

    Shapes mirror the board validator slip category reader exactly:
    the daily shape with a slips list, the re-run shape mapping a
    category name to its legs, and a bare list of slip records.
    Free-text run metadata beside the slips is not a slip and is
    skipped. A mixed legs list, a category record with no legs
    list, and any other malformed entry yield one malformed leg so
    the caller fails closed instead of silently dropping a slip.

    Legs stream as entries are scanned, and the scan itself is
    bounded: empty slips and free-text metadata yield no legs, so
    the assessed row bound in assess_board would never see them.
    Past MAX_ASSESSED_INSTANCES scanned entries the scan stops
    and yields one row limit signal instead of reading forever.
    """
    if slips is None:
        return
    scanned = [0]

    def over_bound():
        scanned[0] += 1
        return scanned[0] > MAX_ASSESSED_INSTANCES

    def entry_rows(entry):
        if isinstance(entry, dict) \
                and isinstance(entry.get("legs"), list):
            name = entry.get("name") or entry.get("category") \
                or "unnamed slip"
            for leg in entry["legs"]:
                yield ("slip:%s" % _echo_plain(name), leg)
        else:
            yield ("malformed slip entry", entry)

    if isinstance(slips, dict) and "categories" in slips and "slips" in slips:
        yield ("malformed slip entry categories+slips", slips)
        return
    if isinstance(slips, dict) and "categories" in slips:
        categories = slips.get("categories")
        if not isinstance(categories, dict):
            yield ("malformed slip entry categories", categories)
            return
        for name, entry in categories.items():
            if over_bound():
                yield (_ROW_LIMIT_SOURCE, None)
                return
            if isinstance(entry, dict) and isinstance(entry.get("legs"), list):
                for leg in entry["legs"]:
                    yield ("slip:%s" % _echo_plain(name), leg)
            else:
                yield ("malformed slip entry %s" % _echo_plain(name), entry)
        return
    if isinstance(slips, dict) and "slips" in slips \
            and not isinstance(slips.get("slips"), list):
        yield ("slips file", slips["slips"])
        return
    if isinstance(slips, dict) and isinstance(slips.get("slips"), list):
        for entry in slips["slips"]:
            if over_bound():
                yield (_ROW_LIMIT_SOURCE, None)
                return
            yield from entry_rows(entry)
    elif isinstance(slips, dict):
        for name, slip in slips.items():
            if over_bound():
                yield (_ROW_LIMIT_SOURCE, None)
                return
            if isinstance(slip, dict) \
                    and isinstance(slip.get("legs"), list):
                for leg in slip["legs"]:
                    yield ("slip:%s" % _echo_plain(name), leg)
            elif isinstance(slip, list):
                buffered = []
                mixed = False
                saw_metadata = False
                for item in slip:
                    if over_bound():
                        yield (_ROW_LIMIT_SOURCE, None)
                        return
                    if isinstance(item, dict) or (
                            isinstance(item, str)
                            and item.startswith("sr:match:")):
                        if saw_metadata:
                            mixed = True
                            break
                        buffered.append(item)
                    elif buffered:
                        mixed = True
                        break
                    else:
                        # No leg-like item yet means free-text
                        # run metadata, not a selected pick. A
                        # leg-like item after it makes the list
                        # mixed, exactly as the old scan judged.
                        saw_metadata = True
                if mixed:
                    yield ("malformed slip entry %s"
                           % _echo_plain(name), slip)
                else:
                    for leg in buffered:
                        yield ("slip:%s" % _echo_plain(name), leg)
            elif isinstance(slip, dict):
                yield ("malformed slip entry %s"
                       % _echo_plain(name), slip)
            # Any other value is run metadata beside the slips.
    elif isinstance(slips, list):
        for entry in slips:
            if over_bound():
                yield (_ROW_LIMIT_SOURCE, None)
                return
            yield from entry_rows(entry)
    else:
        yield ("slips file", slips)


def assess_board(verdicts=None, slips=None):
    """Assess every selection and slip leg, with reconciled counts.

    Instances are counted as they will ship: one pick on three slips
    is three assessed instances and one unique pick. Rows are unique
    picks in first-seen order, each carrying its occurrence count
    and every source that named it.
    """
    assessed = []
    selected = 0
    skipped_no_bet = 0
    malformed_verdict_records = 0
    selected_by_event = {}
    cache = {}
    row_limit_exceeded = False

    def assess_cached(row, source):
        # One identity resolves once. Repeated slip instances of
        # the same signed pick reuse the resolution and still
        # count as their own assessed instance.
        if not isinstance(row, dict):
            return assess_pick(row, source=source)
        pick, divergence = _normalise_pick(row)
        key = (_identity(pick),
               _identity_value(pick.get("odds")),
               _identity_value(pick.get("market_id")),
               divergence or "")
        hit = cache.get(key)
        if hit is None:
            hit = assess_pick(row, source=source)
            cache[key] = hit
            return hit
        return dict(hit, sources=[source], occurrences=1)

    verdict_rows, container_defect = _verdict_rows(verdicts)
    if container_defect:
        malformed_verdict_records += 1
        assessed.append({
            "status": "malformed_hard_incident",
            "grade_key": None, "missing_basis": None,
            "reason": container_defect,
            "label": (
                "Grading preflight hard incident: %s, so no "
                "selected pick can be trusted as assessed. "
                "Booking and delivery must stop until the board "
                "record is repaired at cause. No signed pick is "
                "dropped or changed by this refusal."
                % container_defect),
            "pick": {"eventId": None, "market": None,
                     "specifier": None, "outcome": None,
                     "market_family": None,
                     "raw": "verdicts container"},
            "sources": ["selection"], "occurrences": 1})
    for row in verdict_rows:
        if (len(assessed) >= MAX_ASSESSED_INSTANCES
                or selected + skipped_no_bet
                + malformed_verdict_records
                >= MAX_ASSESSED_INSTANCES):
            row_limit_exceeded = True
            break
        if not isinstance(row, dict):
            malformed_verdict_records += 1
            assessed.append(assess_cached(row, source="selection"))
            continue
        raw_verdict = row.get("verdict")
        if isinstance(raw_verdict, str):
            verdict = raw_verdict.upper()
        elif not raw_verdict:
            verdict = ""
        elif _named_size(raw_verdict) is None and isinstance(
                raw_verdict, (bool, int, float, bytes, bytearray)):
            verdict = str(raw_verdict).upper()
        else:
            verdict = "MALFORMED"
        arbiter = row.get("arbiter")
        arbiter_final = (
            (isinstance(arbiter, dict)
             and arbiter.get("mode") == "live")
            or row.get("source") == "arbiter_final")
        if verdict in ("NO_BET", "NO BET") and not arbiter_final:
            skipped_no_bet += 1
            continue
        if verdict and verdict != "SELECTION" and not arbiter_final:
            skipped_no_bet += 1
            continue
        selected += 1
        if row.get("eventId"):
            selected_by_event[
                _identity_value(row["eventId"])] = row
        assessed.append(assess_cached(row, source="selection"))
    slip_instances = 0
    for source, leg in _slip_leg_rows(slips):
        if source == _ROW_LIMIT_SOURCE:
            row_limit_exceeded = True
            break
        if (len(assessed) >= MAX_ASSESSED_INSTANCES
                or slip_instances >= MAX_ASSESSED_INSTANCES):
            row_limit_exceeded = True
            break
        slip_instances += 1
        if isinstance(leg, str) and leg in selected_by_event:
            # A bare event leg carries no market of its own. It
            # resolves through the signed verdict selection for
            # that event, exactly as scoring will read it. A bare
            # event with no selection record stays malformed.
            leg = selected_by_event[leg]
        assessed.append(assess_cached(leg, source=source))
    if row_limit_exceeded:
        assessed.append({
            "status": "malformed_hard_incident",
            "grade_key": None, "missing_basis": None,
            "reason": (
                "the board record passed the grading preflight "
                "row limit of %d assessed instances, so the "
                "remaining rows were not assessed"
                % MAX_ASSESSED_INSTANCES),
            "label": (
                "Grading preflight hard incident: the board "
                "record passed the row limit of %d assessed "
                "instances, so no selected pick past that bound "
                "can be trusted as assessed. Booking and "
                "delivery must stop until the board record is "
                "repaired at cause. No signed pick is dropped "
                "or changed by this refusal."
                % MAX_ASSESSED_INSTANCES),
            "pick": {"eventId": None, "market": None,
                     "specifier": None, "outcome": None,
                     "market_family": None,
                     "raw": "row limit"},
            "sources": ["selection"], "occurrences": 1})

    rows = []
    by_identity = {}
    for item in assessed:
        key = (_identity(item["pick"]), item["status"])
        existing = by_identity.get(key)
        if existing is None:
            by_identity[key] = item
            rows.append(item)
            continue
        existing["occurrences"] += 1
        existing["sources"].extend(item["sources"])

    # Bound the report echo after identity and counting are done.
    # Lawful short values stay exactly as they were. A huge field
    # echoes its first 200 characters and its full length is named
    # beside the pick, so the JSON record stays readable and the
    # signed pick in the board record is never changed here.
    for row in rows:
        lengths = {}
        pick = row.get("pick") or {}
        for field, value in list(pick.items()):
            if isinstance(value, str) and len(value) > _ECHO_LIMIT:
                lengths[field] = len(value)
                pick[field] = value[:_ECHO_LIMIT]
            elif isinstance(value, (bytes, bytearray)):
                lengths[field] = len(value)
                pick[field] = _echo(value)
            elif isinstance(value, (list, tuple, dict, set, frozenset)):
                lengths[field] = len(value)
                pick[field] = _echo(value)
            elif isinstance(value, int) and not isinstance(value, bool) \
                    and value.bit_length() > 664:
                lengths[field] = value.bit_length()
                pick[field] = (
                    "<integer with %d bits, echo bounded>"
                    % value.bit_length())
            elif isinstance(value, float) \
                    and not math.isfinite(value):
                pick[field] = _echo(value)
            elif value is not None and not isinstance(
                    value, (str, bool, int, float)):
                pick[field] = _echo(value)
        if lengths:
            row["pick_echo_lengths"] = lengths
        row["sources"] = [_echo_plain(source)
                          for source in row["sources"]]
        grade_key = row.get("grade_key")
        if isinstance(grade_key, str) and len(grade_key) > _ECHO_LIMIT:
            row["grade_key_echo_length"] = len(grade_key)
            row["grade_key"] = grade_key[:_ECHO_LIMIT]
        elif isinstance(grade_key, (bytes, bytearray, list, tuple,
                                    dict, set, frozenset)):
            row["grade_key_echo_length"] = len(grade_key)
            row["grade_key"] = _echo(grade_key)
        elif isinstance(grade_key, int) \
                and not isinstance(grade_key, bool) \
                and grade_key.bit_length() > 664:
            row["grade_key_echo_length"] = grade_key.bit_length()
            row["grade_key"] = _echo(grade_key)
        elif isinstance(grade_key, float) \
                and not math.isfinite(grade_key):
            row["grade_key"] = _echo(grade_key)
        elif grade_key is not None and not isinstance(
                grade_key, (str, bool, int, float)):
            row["grade_key"] = _echo(grade_key)

    def instances(status):
        return sum(row["occurrences"] for row in rows
                   if row["status"] == status)

    counts = {
        "selected_picks": selected,
        "slip_leg_instances": slip_instances,
        "assessed_instances": len(assessed),
        "unique_picks": len(rows),
        "gradeable": sum(1 for row in rows
                         if row["status"] == "gradeable"),
        "gradeable_instances": instances("gradeable"),
        "known_not_gradeable": sum(
            1 for row in rows if row["status"] == "known_not_gradeable"),
        "known_not_gradeable_instances": instances("known_not_gradeable"),
        "unmapped_hard_incidents": sum(
            1 for row in rows
            if row["status"] == "unmapped_hard_incident"),
        "unmapped_hard_incident_instances": instances(
            "unmapped_hard_incident"),
        "malformed_hard_incidents": sum(
            1 for row in rows
            if row["status"] == "malformed_hard_incident"),
        "malformed_hard_incident_instances": instances(
            "malformed_hard_incident"),
        "skipped_no_bet": skipped_no_bet,
        "input_verdict_records": (
            selected + skipped_no_bet + malformed_verdict_records),
        "malformed_verdict_records": malformed_verdict_records,
        "row_limit": MAX_ASSESSED_INSTANCES,
        "row_limit_exceeded": 1 if row_limit_exceeded else 0,
    }
    blocked = (counts["unmapped_hard_incidents"]
               + counts["malformed_hard_incidents"])
    return {
        "counts": counts,
        "rows": rows,
        "booking_allowed_by_grading": blocked == 0,
        "decision": (
            "Booking and delivery may proceed past grading preflight "
            "because every selected pick resolved to a grading rule "
            "or to a named missing basis, and no signed pick was "
            "dropped or changed." if blocked == 0 else
            "Booking and delivery must stop at grading preflight "
            "because %d unique selected pick or picks have no "
            "grading rule or cannot be resolved. The signed picks "
            "stay exactly as signed while the missing rule or "
            "record repair is proven at cause." % blocked),
    }


def format_lines(report):
    """Reader-facing count sentence plus one line per named row."""
    counts = report["counts"]
    lines = [
        "Grading preflight counted %d selected pick or picks and "
        "%d slip leg instance or instances, assessed %d instance "
        "or instances across %d unique pick or picks, and found "
        "%d gradeable, %d known not gradeable with the missing "
        "basis named, %d unmapped hard incident or incidents and "
        "%d malformed hard incident or incidents. The %d input "
        "verdict record or records reconcile as %d selected, %d "
        "no bet record or records skipped because they carry no "
        "selected pick to grade, and %d malformed verdict "
        "record or records."
        % (counts["selected_picks"], counts["slip_leg_instances"],
           counts["assessed_instances"], counts["unique_picks"],
           counts["gradeable"], counts["known_not_gradeable"],
           counts["unmapped_hard_incidents"],
           counts["malformed_hard_incidents"],
           counts["input_verdict_records"],
           counts["selected_picks"], counts["skipped_no_bet"],
           counts["malformed_verdict_records"]),
        report["decision"],
    ]
    for row in report["rows"]:
        if row["status"] != "gradeable":
            lines.append(
                "%s It appears %d time or times from %s."
                % (row["label"], row["occurrences"],
                   ", ".join(row["sources"])))
    return lines


def _load_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Resolve every selected pick through the grading "
                    "adapter before booking or delivery.")
    parser.add_argument("verdicts", help="verdicts JSON file")
    parser.add_argument("--slips", help="slips JSON file")
    parser.add_argument("--json-out",
                        help="write the full preflight record here")
    args = parser.parse_args(argv)
    report = assess_board(
        verdicts=_load_json(args.verdicts),
        slips=_load_json(args.slips) if args.slips else None)
    for line in format_lines(report):
        print(line)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
    return 0 if report["booking_allowed_by_grading"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
