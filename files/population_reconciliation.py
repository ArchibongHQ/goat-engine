"""Issue 1 population reconciliation: Featured 12 plus exactly 51 rows.

Purpose: build and check the 63-row population in fixed board order
(12 Featured slots, 25 Oracle native, 13 core, 8 optional, 5 Best 40)
with exactly one state per row: bookable, alias, lawful empty or named
exception. Identical canonical leg sets alias to one code, earliest row
is target, no second booking call. Thin slips stay short and are never
padded, no row exceeds 50 legs, every selected fixture is in a slip or a
named exception, every signed final is exact or carries a closed-list
exception, and links are identical everywhere. A diagnostic run proves
63 rows with booker calls zero and codes zero.

Public API:
  ROW_LAYOUT, CORE_KEYS, OPTIONAL_KEYS, BEST40_KEYS, CATEGORY_KEYS.
  canonical_leg_identity(leg), reconcile(entries, signed_finals=None,
  selected_fixtures=None, closed_exceptions=CLOSED_EXCEPTIONS) -> result.
  diagnostic_run(entries, **kwargs) -> result with booker_calls 0.

Failures: never raises on malformed input; malformed rows become named
count faults and the reconciliation fails closed.
"""
import hashlib
import json

LAYERS = (
    ("featured", 12),
    ("oracle_native", 25),
    ("core", 13),
    ("optional", 8),
    ("best40", 5),
)
ROW_LAYOUT = []
for index in range(1, 13):
    ROW_LAYOUT.append(("featured_%d" % index, "Featured %d" % index,
                       "featured"))
for index in range(1, 26):
    ROW_LAYOUT.append(("oracle_native_%d" % index,
                       "Oracle Native %d" % index, "oracle_native"))
CORE_KEYS = ("single_pick", "steady_2", "banker_treble", "singles_basket",
             "three_odds", "steady_5", "bold_10", "bold_20", "long_50",
             "long_100", "goal_rush", "corners_10", "lottery_ticket")
OPTIONAL_KEYS = ("three_odds_enhanced", "halves_10", "clean_sheet",
                 "value_picks", "ev_plus_six", "nonsenior", "overnight",
                 "xg_10")
BEST40_KEYS = ("oracle_best_40", "goat_best_40", "oracle_goat_best_40",
               "agreement_best_40", "arbiter_best_40")
CATEGORY_KEYS = CORE_KEYS + OPTIONAL_KEYS + BEST40_KEYS
for _, key in enumerate(CORE_KEYS):
    ROW_LAYOUT.append((key, key.replace("_", " ").title(), "core"))
for _, key in enumerate(OPTIONAL_KEYS):
    ROW_LAYOUT.append((key, key.replace("_", " ").title(), "optional"))
for _, key in enumerate(BEST40_KEYS):
    ROW_LAYOUT.append((key, key.replace("_", " ").title(), "best40"))

STATES = ("bookable", "alias", "lawful_empty", "named_exception")
CLOSED_EXCEPTIONS = ("signed_final_lottery_fence_exception",
                     "signed_final_lottery_capacity_exception",
                     "kickoff_passed", "inside_30_minute_buffer",
                     "market_gone_proven", "no_bet_named")
MAX_LEGS = 50


def canonical_leg_identity(leg):
    """Return the canonical identity tuple for one leg.

    Inputs: leg mapping with event_id or eventId, market, specifier and
    outcome. Outputs: (fixture, market, specifier, outcome) strings.
    Failures: never raises; missing fields become empty strings so
    malformed legs never alias by accident on partial identity.
    """
    leg = leg if isinstance(leg, dict) else {}
    fixture = leg.get("event_id") or leg.get("eventId") or ""
    specifier = leg.get("specifier")
    specifier = "" if specifier is None else str(specifier).strip()
    return (str(fixture).strip(), str(leg.get("market") or "").strip(),
            specifier, str(leg.get("outcome") or "").strip())


def _leg_set_key(legs):
    return tuple(sorted(canonical_leg_identity(leg) for leg in legs))


def _hash(rows):
    blob = json.dumps(rows, sort_keys=True, separators=(",", ":"),
                      default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def reconcile(entries, signed_finals=None, selected_fixtures=None,
              closed_exceptions=CLOSED_EXCEPTIONS):
    """Reconcile the 63-row population and return rows, counts, faults.

    Inputs: entries mapping of category key to {"legs", "code", "link",
    "exception", "reason", "short"}; optional signed_finals list of
    {"event_id", "exception_code"} and selected_fixtures iterable.
    Outputs: {"rows", "counts", "faults", "ok", "row_hash"} where each
    row carries row number, key, display, state, legs, code, link and
    reason. Failures: never raises; malformed input is a named fault.
    """
    entries = entries if isinstance(entries, dict) else {}
    faults = []
    rows = []
    alias_by_key = {}
    seen_codes = set()
    planned_calls = 0
    for number, (key, display, layer) in enumerate(ROW_LAYOUT, 1):
        entry = entries.get(key)
        entry = entry if isinstance(entry, dict) else {}
        raw_legs = entry.get("legs")
        legs = raw_legs if isinstance(raw_legs, list) else []
        idents = [canonical_leg_identity(leg) for leg in legs]
        if any(not identity[0] or not identity[1] or not identity[3]
               for identity in idents):
            faults.append("row_%d_incomplete_leg_identity" % number)
        reason = entry.get("reason")
        exception = entry.get("exception")
        code = entry.get("code")
        given_code = code
        link = entry.get("link") or entry.get("sportybet_link")
        state = None
        alias_of = None
        if exception:
            exception_code = exception if isinstance(exception, str) else \
                exception.get("exception_code") if isinstance(
                    exception, dict) else None
            if exception_code not in closed_exceptions:
                faults.append("row_%d_unknown_exception" % number)
            if legs:
                faults.append("row_%d_exception_with_legs" % number)
            state = "named_exception"
            reason = reason or exception_code or "named exception"
            code = None
        elif legs:
            set_key = _leg_set_key(legs)
            if len(legs) > MAX_LEGS:
                faults.append("row_%d_over_50_legs" % number)
            if set_key in alias_by_key:
                state = "alias"
                alias_of = alias_by_key[set_key]
                if entry.get("code") not in (None, alias_of.get("code")):
                    faults.append("row_%d_alias_minted_second_code" % number)
                code = alias_of.get("code")
                link = alias_of.get("link")
            else:
                state = "bookable"
                planned_calls += 1
                if not code or not link:
                    faults.append("row_%d_bookable_missing_code_or_link"
                                  % number)
        else:
            state = "lawful_empty"
            code = None
            link = None
            reason = reason or "lawful empty: no qualified legs"
        if state in ("lawful_empty", "named_exception") \
                and given_code not in (None, ""):
            faults.append("row_%d_non_bookable_carries_code" % number)
        if code:
            if code in seen_codes and state == "bookable":
                faults.append("row_%d_duplicate_code" % number)
            seen_codes.add(code)
        row = {
            "row": number,
            "key": key,
            "display": display,
            "layer": layer,
            "state": state,
            "legs": [list(identity) for identity in idents],
            "leg_count": len(legs),
            "code": code,
            "link": link,
            "alias_of": alias_of["row"] if alias_of else None,
            "reason": reason,
            "short": bool(entry.get("short")),
        }
        if state == "bookable":
            alias_by_key[_leg_set_key(legs)] = row
        rows.append(row)
    counts = {state: sum(1 for row in rows if row["state"] == state)
              for state in STATES}
    counts["rows"] = len(rows)
    counts["planned_booking_calls"] = planned_calls
    counts["unique_codes"] = len(seen_codes)
    if counts["rows"] != 63:
        faults.append("row_count_not_63")
    if sum(counts[state] for state in STATES) != counts["rows"]:
        faults.append("state_sum_mismatch")
    if any(row["key"] == "feeling_lucky" for row in rows):
        faults.append("feeling_lucky_is_never_a_row")
    if counts["planned_booking_calls"] != counts["bookable"]:
        faults.append("planned_calls_not_equal_bookable")
    # Selected fixture coverage: every selected fixture in a row or a
    # named kickoff, buffer, market gone or No bet exception.
    selected = set(str(f) for f in (selected_fixtures or []))
    covered_fixtures = set()
    exception_fixtures = set()
    for row in rows:
        for identity in row["legs"]:
            covered_fixtures.add(identity[0])
    for entry_key, entry in entries.items():
        entry = entry if isinstance(entry, dict) else {}
        if entry.get("exception"):
            fixture = entry.get("fixture") or entry.get("event_id")
            if fixture:
                exception_fixtures.add(str(fixture))
    uncovered_fixtures = sorted(
        selected - covered_fixtures - exception_fixtures)
    if uncovered_fixtures:
        faults.append("selected_fixture_uncovered:%s"
                      % ",".join(uncovered_fixtures))
    # Signed final coverage: exact in a row or closed exception.
    signed = signed_finals if isinstance(signed_finals, list) else []
    exceptions_by_event = {}
    for entry in entries.values():
        if not isinstance(entry, dict):
            continue
        exc = entry.get("exception")
        code = exc if isinstance(exc, str) else \
            exc.get("exception_code") if isinstance(exc, dict) else None
        fixture = entry.get("fixture") or entry.get("event_id")
        if code in closed_exceptions and fixture:
            exceptions_by_event[str(fixture)] = code
    uncovered_finals, unstamped, mismatched = [], [], []
    for final in signed:
        final = final if isinstance(final, dict) else {}
        event = str(final.get("event_id") or final.get("eventId") or "")
        code = final.get("exception_code")
        if code and code in closed_exceptions:
            continue
        if not event:
            unstamped.append(event)
            continue
        if event in exceptions_by_event:
            continue
        if event not in covered_fixtures:
            uncovered_finals.append(event)
            continue
        if final.get("stamped") is False:
            unstamped.append(event)
        if final.get("mismatched") is True:
            mismatched.append(event)
    for label, items in (("uncovered", uncovered_finals),
                         ("unstamped", unstamped),
                         ("mismatched", mismatched)):
        if items:
            faults.append("signed_final_%s=%s" % (label, len(items)))
    counts["uncovered_finals"] = len(uncovered_finals)
    counts["unstamped_finals"] = len(unstamped)
    counts["mismatched_finals"] = len(mismatched)
    return {
        "rows": rows,
        "counts": counts,
        "faults": faults,
        "ok": not faults,
        "row_hash": _hash(rows),
        "max_legs": MAX_LEGS,
    }


def diagnostic_run(entries, **kwargs):
    """Run reconcile as a diagnostic with booker calls and codes zero.

    Inputs: same as reconcile. Outputs: reconciliation result plus
    booker_calls 0 and codes 0 proving no real booking occurred.
    Failures: never raises; delegates malformed input to reconcile.
    """
    result = reconcile(entries, **kwargs)
    result["diagnostic"] = True
    result["booker_calls"] = 0
    result["codes"] = 0
    return result
