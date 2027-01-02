"""Live Arbiter producer from one frozen GOAT run bucket.

Peter order 20 Dec 2026: Arbiter is live, not shadow. For every
future fixture it must choose the GOAT pick or the Oracle pick. It
never rejects both as No bet, never invents a third pick, and never
swaps to another market.

GOAT card: the verdict selection when present, else the story pick,
else the best evaluated family line. That is GOAT analysis pick for
every fixture, even when slip gates fail.

Oracle card: Oracle exactly as imported, run through the adapter
by the card producers in arbiter_producers.py over the same frozen
bucket. This module never ranks GOAT candidates into a copied
producer card and never calls that Oracle. If imported Oracle
returns no pick, its own reason travels on a No bet Oracle card
and the Arbiter chooses the GOAT pick and records why. The
joining layer never copies GOAT coverage, honesty, story,
coherence, or audit values onto the Oracle card.

Judge checker: a checker injected by the caller fact-checks
disagreements through the registered route. With no judge
injected, or the judge unavailable or out of token, the
deterministic evidence checker and scorecard decide and the
record, the summary, the presentation and the board stamp name
that fallback plainly. No model fact check is claimed.

Slips fill through the repository slip builder from the Arbiter
final picks only, under the approved slip rules, with no padding
and no run folder sorting.

Output: arbiter_record.json, verdicts_arbiter.json and
slips_arbiter.json for audit, plus the applied finals promoted
into the canonical verdicts.json and slips.json every consumer
reads. The pre-Arbiter source is kept as verdicts_pre_arbiter.json
so a rerun rebuilds from the GOAT board, never from its own
finals. Sidecars alone shipped a pre-Arbiter board on 23 Dec 2026:
76 selections, headline pool 2, 9 games booked, most slips empty,
while the sidecar held 21 bookable clean legs. Each promoted row
carries an arbiter stamp naming both engine picks, the chosen
engine and the final pick at the odds that engine chose. The
Arbiter record
chooses one engine pick for every fixture and never rejects both
picks, but the board verdict keeps its own gates. A no bet verdict
stays no bet with its reason, because a story pick behind a no bet
gate is not a board selection, and the Arbiter choice stands in
the stamp for the record and for scoring. For a selection, the
chosen leg is the final record that feeds the slips and the
report, with the headline naming that same leg. A selection that
the Arbiter chose as written keeps the board slip eligibility and
gate labels the engine gates decided for that exact leg. A
different chosen leg is re-gated in one place. The Arbiter record
eligibility is its own audit gate and is stamped under its own
name. It never overwrites board slip eligibility. The whole
board is verified before booking, and any failure withholds
loudly with the fix named.
For a selection, the headline equals the Arbiter final and any
written divergence is named. Eligibility is derived in one place
for selection and No bet rows alike, a No bet row deriving not
eligible, and every row carries a booking trace. The whole
board verifier then withholds a collapsed or contradictory board
before booking.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arbiter_card
import arbiter_core
import board_generation
import arbiter_judge
import arbiter_live
import claimed_probability
import leg_parity
import arbiter_producers
from market_register import is_simulated_fixture

WAT = timezone(timedelta(hours=1))


def _rows(data, key):
    if isinstance(data, dict):
        return data.get(key) or data.get("rows") or []
    return data or []


def _kickoff(row):
    value = row.get("kickoff_wat") or row.get("kickoff")
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WAT)
    return parsed


_POOL_REASON_WORDS = {
    "clean_capacity": "the clean slips had no capacity left "
                      "for this fixture",
    "family_or_handicap_share_cap_or_clean_capacity":
        "a market family or handicap share cap, or clean slip "
        "capacity, left no room for this fixture",
    "lottery_full_40": "the Lottery ticket already carries "
                       "forty legs",
    "nonsenior_routing_not_in_nonsenior_slip":
        "this is a nonsenior fixture and the nonsenior slip "
        "did not carry it",
    "audit_not_supported": "the evidence check did not "
                           "support this pick",
    "thin_data": "the data for this fixture is thin",
    "under_direction": "the pick is an Under or both teams "
                       "to score No direction, which never "
                       "slips",
    "corners_flag_off": "corners legs are switched off on "
                        "this board",
    "srl_simulated": "this is a simulated fixture, which is "
                     "banned",
    "excluded_event_id": "this fixture was excluded by "
                         "identifier before slips were built",
}


def _plain_pool_reason(reason):
    """Pool reason code in plain words at the census boundary.

    Lane 284, 25 Dec 2026: uncovered reasons arrived as codes
    such as clean_capacity, named but not plain words, so the
    census sentence claimed a reason the reader could not
    read. Known codes translate with the code kept in
    brackets for audit. A reason already carrying plain words
    passes unchanged. An unknown code is spelled out with
    its underscores opened, never silently dropped.
    """
    text = str(reason or "").strip()
    if not text or " " in text:
        return text
    parts = []
    for code in text.split(";"):
        code = code.strip()
        if not code:
            continue
        if code.startswith("slip_contract:"):
            inner = code.split(":", 1)[1]
            parts.append(
                "the slip contract check refused this leg (%s)"
                % inner.replace("_", " "))
        elif code in _POOL_REASON_WORDS:
            parts.append("%s (pool code %s)"
                         % (_POOL_REASON_WORDS[code], code))
        elif ":" in code:
            head, tail = code.split(":", 1)
            parts.append("%s: %s (pool code %s)"
                         % (head.replace("_", " "),
                            tail.replace("_", " "), code))
        else:
            parts.append("%s (pool code %s)"
                         % (code.replace("_", " "), code))
    return "; ".join(parts)



def _census_leg_identity(row):
    """Event, market, specifier, outcome normalised for census.

    One identity discipline: leg_parity.signed_leg_identity,
    the signed final proof reader. Canonical market, specifier
    value with decimal spelling normalised, outcome collapsed
    and lowered. A synthetic same-fixture leg therefore never
    matches the exact signed identity, and an alias spelling
    of the signed market still does. Odds never identity.
    """
    import arbiter_census_recount as acr
    return acr.identity_tuple(row)


def _census_identity_record(row):
    """Signed identity as recorded, with its identity hash."""
    import arbiter_census_recount as acr
    return acr.identity_record(row)


# rule-map: D37 effect=exclusion lines=3
_LOTTERY_FENCE_REASONS = frozenset({
    "lottery_odds_out_of_band", "lottery_confidence_below_50",
    "lottery_lb_ev_below_floor", "lottery_thin_data"})


# rule-map: D37 effect=exclusion lines=9
def _valid_named_exception_row(row):
    """Peter D37: only a real named exception row counts.

    The Lottery capacity exception, gen1217 replay 2 Jan
    2027, counts only with its capacity proof recorded:
    fifty Lottery legs, fifty sole exact, the exact reason.
    """
    reasons = row.get("reasons") if isinstance(row, dict) else None
    ident = row.get("exact_identity") if isinstance(row, dict) else None
    if not (isinstance(row, dict) and row.get("event_id")
            and isinstance(ident, dict)
            and str(ident.get("event_id") or "")
            == str(row["event_id"])):
        return False
    if row.get("exception_code") == \
            "signed_final_lottery_capacity_exception":
        return bool(
            reasons == ["lottery_capacity_full_sole_exact"]
            and row.get("lottery_leg_count") == 50
            and row.get("lottery_sole_exact_leg_count") == 50)
    return bool(row.get("exception_code") ==
                "signed_final_lottery_fence_exception"
                and isinstance(reasons, list) and reasons
                and all(isinstance(r, str) for r in reasons)
                and set(reasons) <= _LOTTERY_FENCE_REASONS)


def _d37_exception_valid(row, *probe_sources):
    """True only for a D37 exception recomputed from the signed final.

    Inputs: builder exception row and signed-final source rows
    (applied verdict first, final record second when present).
    Output: bool. Failure: any missing, forged, mismatched or
    unknown exception, or reasons that do not recompute exactly
    from the canonical builder leg, returns False.
    """
    if not _valid_named_exception_row(row):
        return False
    sources = [src for src in probe_sources if isinstance(src, dict)]
    verdict = dict(sources[0]) if sources else {}
    final = {}
    for src in sources[1:]:
        final.update(src)
    event_id = str(row["event_id"])
    probe_event = str(verdict.get("eventId")
                      or verdict.get("event_id") or "").strip()
    if probe_event and probe_event != event_id:
        return False
    market = verdict.get("market") or final.get("market")
    outcome = verdict.get("outcome") or final.get("outcome")
    # A missing or blank signed identity proves nothing.
    if not str(market or "").strip() \
            or not str(outcome or "").strip():
        return False
    signed = {
        "eventId": event_id,
        "market": market,
        "specifier": verdict.get("specifier")
        or final.get("specifier") or "",
        "outcome": outcome,
    }
    if _census_leg_identity(row.get("exact_identity") or {}) \
            != _census_leg_identity(signed):
        return False
    verdict.update(signed)
    arbiter = verdict.get("arbiter") \
        if isinstance(verdict.get("arbiter"), dict) else {}
    stamp = arbiter.get("final_pick") \
        if isinstance(arbiter.get("final_pick"), dict) else {}
    if final.get("probability") is not None:
        try:
            import leg_parity as _lp
            if _lp.final_stamp_disagrees(stamp, final):
                return False
        except Exception:  # noqa: BLE001 - fail closed
            return False
        if not stamp:
            stamp = dict(final)
    if not stamp:
        confidence = verdict.get("confidence")
        stamp = {
            "event_id": event_id, "market": market,
            "specifier": signed["specifier"], "outcome": outcome,
            "probability": (confidence / 100.0
                            if isinstance(confidence, (int, float))
                            and not isinstance(confidence, bool)
                            else None),
            "odds": verdict.get("odds"),
            "lower_bound_ev": verdict.get("lower_bound_ev")
            if verdict.get("lower_bound_ev") is not None
            else verdict.get("lb_ev"),
        }
    verdict["arbiter"] = dict(arbiter, final_pick=stamp)
    verdict["arbiter_final"] = True
    try:
        import leg_parity
        # One canonical probe: the builder leg itself, so stale
        # confidence or lower bound on a hybrid row restamps
        # identically on every surface.
        leg = leg_parity.exact_final_leg(verdict)
        if row.get("exception_code") == \
                "signed_final_lottery_capacity_exception":
            return leg_parity \
                .signed_final_lottery_capacity_exception(
                    leg, verdict, lottery_leg_count=50,
                    lottery_sole_exact_leg_count=50) is not None
        # rule-map: D37 effect=exclusion
        recomputed = leg_parity.signed_final_lottery_fence_exception(
            leg, verdict)
    except Exception:  # noqa: BLE001 - fail closed
        return False
    return bool(recomputed and set(recomputed.get("reasons") or [])
                == set(row.get("reasons") or []))

def category_population_census(categories, final_event_ids,
                               uncovered_reasons=None,
                               builder_status=None,
                               signed_final_identities=None,
                               exact_coverage=None):
    """Category population beside the Arbiter choice census.

    Lane 213 addendum, 25 Dec 2026, supporting the lane 212
    catalogue table. Arbiter finals are the sole input to
    slip population, native Oracle families included through
    verbatim plumbing when that catalogue lands. Adoption of
    Oracle slip categories is not live proven today, so this
    census reports the categories actually built and never
    claims a native family that did not populate. Every
    signed final is either covered by at least one slip leg
    or named uncovered with a reason, so choices, selections
    and slip legs reconcile per category and in total.

    Lane 229 review repair: an identifier is not an exception
    reason, and an empty category with no recorded reason
    fails this census closed. The plain sentence follows the
    counted numbers and never claims a named reason that the
    record does not carry. An uncovered final with no pool
    reason on record is named unexplained, in full words, so
    the drop can never read as a lawful exception.

    Lane 284 re-review repair: the census failed open on an
    empty categories record beside signed finals, the exact
    shape a builder failure returns, and a leg with no event
    identifier counted as one unique fixture under the word
    None. Empty categories beside signed finals, a builder
    failure status, malformed legs and duplicate finals all
    fail this census closed and are named in plain words.
    Pool reason codes translate to plain words here.
    """
    raw_finals = [str(event_id).strip()
                  for event_id in final_event_ids or []
                  if str(event_id or "").strip()]
    finals = []
    duplicate_finals = []
    for event_id in raw_finals:
        if event_id in finals:
            if event_id not in duplicate_finals:
                duplicate_finals.append(event_id)
        else:
            finals.append(event_id)
    reasons = {str(key): _plain_pool_reason(value)
               for key, value in (uncovered_reasons or {}).items()
               if str(value or "").strip()}
    per_category = {}
    covered = set()
    leg_identities = set()
    total_legs = 0
    malformed_legs = 0
    malformed_categories = []
    malformed_category_shapes = []
    if categories is not None \
            and not isinstance(categories, dict):
        malformed_category_shapes.append(
            "the categories record itself")
        categories = {}
    for name, info in (categories or {}).items():
        if not isinstance(info, dict):
            # Lane 350: category info as a list crashed the
            # census with AttributeError. A malformed shape
            # is a named census fault and fails closed,
            # never a crash and never counted population.
            malformed_category_shapes.append(str(name))
            per_category[name] = {
                "legs": 0, "unique_fixtures": 0,
                "empty_reason": None,
            }
            continue
        legs = info.get("legs") or []
        if not isinstance(legs, list):
            malformed_category_shapes.append(str(name))
            legs = []
        events = []
        for leg in legs:
            event_id = None
            if isinstance(leg, dict):
                event_id = leg.get("event_id") or leg.get("eventId")
            if event_id is None \
                    or not str(event_id).strip() \
                    or str(event_id).strip() == "None":
                malformed_legs += 1
                if name not in malformed_categories:
                    malformed_categories.append(name)
                continue
            events.append(str(event_id).strip())
            leg_identities.add(_census_leg_identity(leg))
        covered.update(events)
        total_legs += len(legs)
        per_category[name] = {
            "legs": len(legs),
            "unique_fixtures": len(set(events)),
            "empty_reason": (info or {}).get("empty_reason"),
        }
    empty_without_reason = sorted(
        name for name, row in per_category.items()
        if not row["legs"]
        and not str(row.get("empty_reason") or "").strip())
    uncovered_ids = [event_id for event_id in finals
                     if event_id not in covered]
    uncovered = [{
        "event_id": event_id,
        "reason": reasons.get(event_id) or (
            "unexplained: no slip leg carried this signed "
            "final and no pool record named a reason, so "
            "this drop is a defect to fix before booking, "
            "never a lawful exception"),
    } for event_id in uncovered_ids]
    filled = sum(1 for row in per_category.values() if row["legs"])
    empty = len(per_category) - filled
    faults = []
    if not per_category and finals:
        faults.append(
            "no categories were built beside %s signed "
            "final%s, so this census proves no population"
            % (len(finals), "" if len(finals) == 1 else "s"))
    if builder_status and str(builder_status) != "built":
        faults.append(
            "the slip builder failed closed with status %s, "
            "so no category population is proven"
            % builder_status)
    if malformed_legs:
        faults.append(
            "%s malformed leg%s with no event identifier in "
            "%s, named malformed and never counted as a "
            "unique fixture"
            % (malformed_legs,
               "" if malformed_legs == 1 else "s",
               ", ".join(malformed_categories)))
    if duplicate_finals:
        faults.append(
            "duplicate signed final event identifiers were "
            "counted once and named: %s"
            % ", ".join(duplicate_finals))
    if malformed_category_shapes:
        faults.append(
            "malformed category record shape in %s, named "
            "malformed and counted as no population"
            % ", ".join(malformed_category_shapes))
    if empty_without_reason:
        empty_words = (
            "%s empty, %s of them without a named reason "
            "(%s), so this census does not prove lawful "
            "emptiness and fails closed"
            % (empty, len(empty_without_reason),
               ", ".join(empty_without_reason)))
    else:
        empty_words = "%s empty with a named reason each" % empty
    # Exact coverage beside fixture coverage, lane616 commit 3.
    # Fixture coverage counts any slip leg for the fixture. Exact
    # coverage counts only the signed market, specifier, and
    # outcome itself. Synthetic-only finals are fixture covered
    # and exact uncovered, named separately, never a lawful
    # exception by themselves.
    identity_rows = []
    seen_identity_events = set()
    for row in signed_final_identities or []:
        if not isinstance(row, dict):
            continue
        event_id = str(row.get("eventId")
                       or row.get("event_id") or "").strip()
        if not event_id or event_id in seen_identity_events:
            continue
        seen_identity_events.add(event_id)
        identity_rows.append(row)
    if identity_rows:
        exact_covered_ids = [
            str(row.get("eventId") or row.get("event_id"))
            for row in identity_rows
            if _census_leg_identity(row) in leg_identities]
        fixture_covered_ids = [
            event_id for event_id in finals
            if event_id in covered]
    else:
        fixture_covered_ids = [
            event_id for event_id in finals
            if event_id in covered]
        # Without signed identities exact coverage cannot be
        # judged apart from fixture coverage; legacy callers keep
        # the fixture count and no exact fault is invented.
        exact_covered_ids = list(fixture_covered_ids)
    exact_covered_set = set(exact_covered_ids)
    fixture_covered_set = set(fixture_covered_ids)
    identity_by_event = {
        str(row.get("eventId") or row.get("event_id")): row
        for row in identity_rows}
    builder_refusals = {}
    builder_exceptions = {}
    if isinstance(exact_coverage, dict):
        for row in exact_coverage.get("exact_uncovered") or []:
            if isinstance(row, dict) and row.get("event_id"):
                builder_refusals[str(row["event_id"])] = row
        for row in exact_coverage.get(
                "exact_named_exceptions") or []:
            if isinstance(row, dict) and row.get("event_id") \
                    and _d37_exception_valid(
                        row, identity_by_event.get(
                            str(row["event_id"])) or {}):
                builder_exceptions[str(row["event_id"])] = row
    # Peter D37: a valid named exception is not synthetic-only
    # coverage. The classifiers must agree, so the exception
    # leaves this list here, in the builder record and in the
    # fresh census. Synthetic coverage without one still faults.
    synthetic_only_ids = [
        event_id for event_id in finals
        if event_id in fixture_covered_set
        and event_id not in exact_covered_set
        and event_id not in builder_exceptions]
    exact_uncovered = []
    exact_named_exceptions = []
    for event_id in finals:
        if event_id in exact_covered_set:
            continue
        if event_id in builder_exceptions:
            exact_named_exceptions.append(
                builder_exceptions[event_id])
            continue
        builder_row = builder_refusals.get(event_id) or {}
        exact_uncovered.append({
            "fault": "exact_final_uncovered",
            "event_id": event_id,
            "exact_identity": (
                builder_row.get("exact_identity")
                or _census_identity_record(
                    identity_by_event.get(event_id) or {})),
            "category_refusals": (
                builder_row.get("category_refusals") or {}),
            "reason": reasons.get(event_id) or (
                "unexplained: the exact signed leg reached no "
                "slip claim and no builder record named a "
                "category refusal, so synthetic fixture coverage "
                "never cures this drop"),
        })
    if identity_rows and exact_uncovered:
        faults.append(
            "exact coverage %s of %s signed finals, with %s "
            "exact signed final%s missing as themselves (%s), "
            "so downstream finality is not proven"
            % (len(exact_covered_ids), len(finals),
               len(exact_uncovered),
               "" if len(exact_uncovered) == 1 else "s",
               ", ".join(row["event_id"]
                         for row in exact_uncovered)))
    fault_words = ""
    if faults:
        fault_words = (" Census fault: %s. This census is "
                       "incomplete, names a fix item, and is "
                       "never a withholding gate by itself."
                       % "; ".join(faults))
    return {
        "categories": per_category,
        "category_count": len(per_category),
        "filled_categories": filled,
        "empty_categories": empty,
        "empty_categories_without_reason": empty_without_reason,
        "census_complete": not empty_without_reason
        and not faults,
        # A10 adopted 25 Dec 2026 under Peter delegated
        # approval: macro floors and funnel counts are
        # fix-item triggers, never withholding gates by
        # themselves, unless a named check rests on a
        # recorded Peter ruling. No consumer withholds on
        # this census alone; builder failure and empty
        # slips withhold through their own named checks.
        "fix_item_trigger": bool(faults or empty_without_reason),
        "withholding_gate": False,
        "census_faults": faults,
        "builder_status": builder_status,
        "malformed_legs": malformed_legs,
        "malformed_leg_categories": malformed_categories,
        "malformed_category_shapes":
            malformed_category_shapes,
        "duplicate_final_event_ids": duplicate_finals,
        "total_legs": total_legs,
        "signed_finals": len(finals),
        "finals_covered_by_slip_legs": len(finals) - len(uncovered),
        "finals_uncovered": uncovered,
        "finals_uncovered_event_ids": uncovered_ids,
        "fixture_covered_finals": len(fixture_covered_ids),
        "fixture_covered_event_ids": fixture_covered_ids,
        "exact_covered_finals": len(exact_covered_ids),
        "exact_covered_event_ids": exact_covered_ids,
        "synthetic_only_finals": len(synthetic_only_ids),
        "synthetic_only_event_ids": synthetic_only_ids,
        "exact_uncovered_finals": len(exact_uncovered),
        "exact_uncovered": exact_uncovered,
        "exact_uncovered_event_ids": [
            row["event_id"] for row in exact_uncovered],
        "exact_named_exceptions": exact_named_exceptions,
        "exact_named_exception_event_ids": [
            row["event_id"] for row in exact_named_exceptions],
        "exact_coverage_record": exact_coverage,
        "oracle_native_categories_live_proven": False,
        "plain": (
            "Slip population built %s categories, %s filled and "
            "%s, %s legs in total. Signed Arbiter finals "
            "covered by at least one slip leg: %s of %s, "
            "fixture coverage %s of %s, exact coverage %s of %s, "
            "synthetic-only %s. Every "
            "uncovered final is named by event identifier with "
            "its reason, and an uncovered final with no pool "
            "reason on record is named unexplained. Oracle "
            "native slip categories are not live proven on "
            "this board.%s"
            % (len(per_category), filled, empty_words,
               total_legs, len(finals) - len(uncovered),
               len(finals), len(fixture_covered_ids),
               len(finals), len(exact_covered_ids), len(finals),
               len(synthetic_only_ids), fault_words)),
    }


def reconciliation_record(result, applied, universe_rows,
                          selected_rows, skipped,
                          buffer_exclusions, future_only=True):
    """Arbiter choices reconciled to applied board rows.

    Lane 229 review repair, 25 December 2026. The first
    record set signed selections equal to the summary chosen
    count, which counts fixtures with a final pick. Applied
    selections can be fewer: a No bet verdict row keeps its
    verdict with the final in the stamp for the record and
    scoring, and a malformed final record is refused and
    clears the stamp. This record counts signed selections
    from the applied rows themselves, names every choice
    that did not become a signed selection by event and
    reason, counts producer skips by reason with one name
    carrying one meaning, and reconciles the universe rows
    to signing. The plain sentence follows the counted
    numbers. On the all-fixtures pass the buffer exclusion
    did not run, and the sentence says so instead of
    printing a buffer claim that never happened.

    Lane 284 re-review repair: the record trusted the
    summary counts it exists to prove, so a summary chosen
    count diverging from the fixtures carrying a final pick
    printed arithmetic that never reconciled and named no
    fault, the original 29 against 27 defect class. Summary
    chosen is cross-checked against the final-pick fixture
    count and chosen GOAT plus chosen Oracle against chosen.
    Duplicate applied rows for one event are deduped by
    name, never double counted and never contradicting the
    signed count with a No bet exclusion for the same event.
    Every mismatch is a named fault in the record and the
    plain sentence, and counts_consistent is false.
    """
    result = result if isinstance(result, dict) else {}
    summary = result.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    fixtures = result.get("fixtures")
    fixtures = fixtures if isinstance(fixtures, list) else []
    applied_by_id = {}
    duplicate_applied = []
    for row in applied or []:
        if not isinstance(row, dict):
            continue
        event_id = str(row.get("eventId"))
        if event_id in applied_by_id:
            if event_id not in duplicate_applied:
                duplicate_applied.append(event_id)
            # A signed selection row wins over a duplicate
            # No bet row for the same event, so the record
            # never counts the event signed and excluded at
            # once. The duplicate itself is named as a fault.
            kept = applied_by_id[event_id]
            if not (kept.get("verdict") == "SELECTION"
                    and kept.get("arbiter_final") is True) \
                    and row.get("verdict") == "SELECTION" \
                    and row.get("arbiter_final") is True:
                applied_by_id[event_id] = row
            continue
        applied_by_id[event_id] = row
    signed = [row for row in applied_by_id.values()
              if row.get("verdict") == "SELECTION"
              and row.get("arbiter_final") is True]
    final_pick_rows = [fixture for fixture in fixtures
                       if isinstance(fixture, dict)
                       and fixture.get("final_pick")]
    final_pick_ids = []
    duplicate_final_picks = []
    for fixture in final_pick_rows:
        event_id = str(fixture.get("event_id"))
        if event_id in final_pick_ids:
            if event_id not in duplicate_final_picks:
                duplicate_final_picks.append(event_id)
        else:
            final_pick_ids.append(event_id)
    exclusions = []
    seen_final_ids = set()
    for fixture in final_pick_rows:
        event_id = str(fixture.get("event_id"))
        if event_id in seen_final_ids:
            continue
        seen_final_ids.add(event_id)
        row = applied_by_id.get(event_id) or {}
        if row.get("verdict") == "SELECTION" \
                and row.get("arbiter_final") is True:
            continue
        if row.get("double_chance_cover_refused_reason"):
            reason = ("the Arbiter final record was refused: "
                      + str(row[
                          "double_chance_cover_refused_reason"]))
        elif row.get("verdict") != "SELECTION":
            reason = (
                "the board verdict stayed No bet, so this "
                "Arbiter choice is kept in the stamp for the "
                "record and for scoring and does not enter "
                "the slip pool")
            if row.get("no_bet_reason"):
                reason += ": " + str(row["no_bet_reason"])
        else:
            reason = (
                "the applied selection carries no explicit "
                "signed final stamp, so this choice did not "
                "become a signed selection and the missing "
                "stamp is the named fault")
        exclusions.append({"event_id": event_id,
                           "reason": reason})
    skipped = list(skipped or [])
    skipped_by_reason = {}
    for entry in skipped:
        reason = str((entry or {}).get("reason") or
                     "reason not recorded")
        skipped_by_reason[reason] = \
            skipped_by_reason.get(reason, 0) + 1
    buffer_exclusions = list(buffer_exclusions or [])
    universe_ids = [str(row.get("eventId"))
                    for row in universe_rows or []
                    if isinstance(row, dict)]
    considered_ids = {str(row.get("eventId"))
                      for row in selected_rows or []
                      if isinstance(row, dict)}
    buffer_ids = {str(entry.get("event_id"))
                  for entry in buffer_exclusions}
    not_considered = [event_id for event_id in universe_ids
                      if event_id not in considered_ids
                      and event_id not in buffer_ids]
    choices = summary.get("chosen")
    chosen_goat = summary.get("chosen_goat")
    chosen_oracle = summary.get("chosen_oracle")
    faults = []
    if not isinstance(choices, int) \
            or isinstance(choices, bool):
        faults.append(
            "summary chosen is not recorded as a count, so "
            "the choice total cannot be proven against the "
            "%s fixtures with a final pick"
            % len(final_pick_ids))
    elif choices != len(final_pick_ids):
        faults.append(
            "summary chosen %s does not match %s fixtures "
            "with a final pick"
            % (choices, len(final_pick_ids)))
    # Lane 350: a missing or non-integer engine split read
    # as consistent and printed None in the plain sentence.
    # The split is part of the proof, so absence faults by
    # name and counts_consistent is false.
    for label, value in (("chosen GOAT", chosen_goat),
                         ("chosen Oracle", chosen_oracle)):
        if not isinstance(value, int) \
                or isinstance(value, bool):
            faults.append(
                "summary %s is not recorded as a count, so "
                "the engine split cannot be proven" % label)
    producer_faults = summary.get("producer_faults")
    if not isinstance(producer_faults, int) \
            or isinstance(producer_faults, bool):
        faults.append(
            "summary producer faults is not recorded as a "
            "count, so producer faults cannot be proven")
    if all(isinstance(value, int)
           and not isinstance(value, bool)
           for value in (choices, chosen_goat, chosen_oracle)) \
            and chosen_goat + chosen_oracle != choices:
        faults.append(
            "chosen GOAT %s plus chosen Oracle %s does not "
            "equal summary chosen %s"
            % (chosen_goat, chosen_oracle, choices))
    if duplicate_applied:
        faults.append(
            "duplicate applied rows for event identifiers "
            "%s were counted once by name"
            % ", ".join(duplicate_applied))
    if duplicate_final_picks:
        faults.append(
            "duplicate final pick fixtures for event "
            "identifiers %s were counted once by name"
            % ", ".join(duplicate_final_picks))
    if len(signed) + len(exclusions) != len(final_pick_ids):
        faults.append(
            "signed selections %s plus named exclusions %s "
            "does not equal %s fixtures with a final pick"
            % (len(signed), len(exclusions),
               len(final_pick_ids)))
    if future_only:
        buffer_words = (
            "Fixtures inside the thirty minute buffer are "
            "excluded by name before signing: %s on this "
            "board." % len(buffer_exclusions))
    else:
        buffer_words = (
            "This was the all-fixtures pass, so the thirty "
            "minute buffer exclusion did not run and no "
            "buffer claim is made for this board.")
    fault_words = ""
    if faults:
        fault_words = (
            " Fault: %s. This record does not reconcile "
            "until the named fault is fixed at cause."
            % "; ".join(faults))
    def _count_words(value):
        return value if isinstance(value, int) \
            and not isinstance(value, bool) else "not recorded"
    plain = (
        "Arbiter made %s choices, %s GOAT and %s Oracle. "
        "Counted on the applied board rows, %s signed "
        "selection%s reached the board, and %s choice%s did "
        "not become a signed selection, each named by event "
        "identifier with its reason. Producer faults with no "
        "final pick: %s. Producer skips before signing: %s, "
        "counted by reason. %s%s"
        % (_count_words(choices), _count_words(chosen_goat),
           _count_words(chosen_oracle), len(signed),
           "" if len(signed) == 1 else "s", len(exclusions),
           "" if len(exclusions) == 1 else "s",
           _count_words(producer_faults), len(skipped),
           buffer_words, fault_words))
    return {
        "universe_verdict_rows": len(universe_ids),
        "rows_considered_for_signing": len(considered_ids),
        "not_considered_for_signing_count": len(not_considered),
        "not_considered_for_signing_event_ids": not_considered,
        "arbiter_choices": choices,
        "final_pick_choices": len(final_pick_ids),
        "chosen_goat": chosen_goat,
        "chosen_oracle": chosen_oracle,
        "counts_consistent": not faults,
        "reconciliation_faults": faults,
        "duplicate_applied_event_ids": duplicate_applied,
        "duplicate_final_pick_event_ids": duplicate_final_picks,
        "producer_faults": summary.get("producer_faults"),
        "signed_selections": len(signed),
        "signed_selection_event_ids": [
            str(row.get("eventId")) for row in signed],
        "choice_to_selection_exclusion_count": len(exclusions),
        "choice_to_selection_exclusions": exclusions,
        "buffer_exclusions": len(buffer_exclusions),
        "buffer_excluded_event_ids": [
            entry["event_id"] for entry in buffer_exclusions],
        "buffer_exclusion_entries": buffer_exclusions,
        "producer_skipped": len(skipped),
        "producer_skipped_entries": skipped,
        "producer_skipped_by_reason": dict(
            sorted(skipped_by_reason.items())),
        "future_only": bool(future_only),
        "plain": plain,
    }


def bookable_rows(rows, now, buffer_minutes=30):
    """Split rows into bookable and named buffer exclusions.

    Lane 213, 25 Dec 2026: Arbiter signed Stade Tunisien and
    CA Bizertin at 13:50 Nigerian time for 14:00 kickoffs,
    inside the thirty minute bookable buffer, so the summary
    counted 29 choices against 27 selections and downstream
    code had to convert two signed finals to No bet. Arbiter
    now never signs a fixture at or inside the buffer. Every
    excluded fixture is named with its kickoff in Nigerian
    time, so choices reconcile to selections exactly. A
    kickoff exactly thirty minutes out is inside the buffer.
    Rows with no readable kickoff stay excluded by the caller
    future check and are not named here.
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=WAT)
    cutoff = now + timedelta(minutes=buffer_minutes)
    kept, excluded = [], []
    for row in rows or []:
        kickoff = _kickoff(row)
        if kickoff is None or kickoff <= now:
            continue
        if kickoff <= cutoff:
            excluded.append({
                "event_id": str(row.get("eventId")),
                "home": row.get("home"), "away": row.get("away"),
                "kickoff_wat": kickoff.isoformat(),
                "reason": (
                    "No bet (buffer): kickoff %s Nigerian time "
                    "is inside the thirty minute bookable "
                    "buffer after the stated board time %s "
                    "Nigerian time, so Arbiter does not sign "
                    "this fixture and it is excluded by name."
                    % (kickoff.isoformat(), now.isoformat()))})
            continue
        kept.append(row)
    return kept, excluded


def restore_missing_kicked_off(rows, listed, now, wall_now=None,
                               buffer_minutes=30):
    """Truthful No bet rows for listed fixtures with no verdict.

    Two clocks govern this row and they must never be merged.
    The stated regeneration time, now, sets the exclusion
    cutoff: a listed fixture kicking off at or before that
    time plus the thirty minute bookable buffer cannot be
    analysed or booked on this board, so it is restored as a
    named No bet row and every listed fixture is accounted
    exactly once. The wall clock, wall_now, sets the label:
    kicked_off only when the kickoff has actually passed at
    the wall clock, buffer when the kickoff is still in the
    future at the wall clock but inside the regeneration
    cutoff. On 25 Dec 2026 the stated regeneration time was
    12:15 Nigerian time and the wall clock read 11:53, so the
    12:00 fixture was wrongly labelled kicked_off and the
    12:30 fixture was deleted with no named exclusion at all,
    leaving fifty-nine listed fixtures and fifty-eight board
    rows. A listed fixture beyond the cutoff is never
    restored here, because its analysis cannot be invented
    and the completeness check must withhold the board
    naming it.
    """
    wall = wall_now or now
    if wall.tzinfo is None:
        wall = wall.replace(tzinfo=WAT)
    cutoff = now + timedelta(minutes=buffer_minutes)
    have = {str(row.get("eventId")) for row in rows or []
            if isinstance(row, dict) and row.get("eventId")}
    restored = []
    try:
        import board_presentation as _bp
    except Exception:
        _bp = None
    for fixture in listed or []:
        if not isinstance(fixture, dict):
            continue
        event_id = str(fixture.get("eventId") or "")
        if not event_id or event_id in have:
            continue
        if event_id.startswith("sr:match:11111111"):
            # Phantom placeholder: excluded by name at
            # acquisition, never restored as a board row.
            continue
        kickoff = _kickoff({
            "kickoff_wat": fixture.get("kickoff_wat")
            or fixture.get("ko") or fixture.get("kickoff")})
        if kickoff is None or kickoff > cutoff:
            continue
        code = "kicked_off" if kickoff <= wall else "buffer"
        if code == "kicked_off":
            reason = (
                "No bet (kicked_off): this listed fixture was "
                "dropped before analysis and kicked off at %s "
                "Nigerian time, so no pick can be booked and "
                "no analysis is invented for it."
                % kickoff.isoformat())
        else:
            reason = (
                "No bet (buffer): this listed fixture kicks "
                "off at %s Nigerian time, inside the thirty "
                "minute bookable buffer after the stated "
                "regeneration time %s Nigerian time, so it is "
                "excluded from this board by name and no "
                "analysis is invented for it."
                % (kickoff.isoformat(), now.isoformat()))
        row = {
            "eventId": event_id,
            "home": fixture.get("home"),
            "away": fixture.get("away"),
            "league": fixture.get("league"),
            "level": fixture.get("level") or "Senior",
            "kickoff_wat": kickoff.isoformat(),
            "verdict": "NO_BET",
            "no_bet_reason_code": code,
            "no_bet_reason": reason,
            "no_bet_bucket": "kicked_off",
            "rationale": reason,
            "market": None, "outcome": None, "odds": None,
            "confidence": None, "specifier": "",
            "thin_data": True, "data_tier": "thin",
            "slip_eligible": False,
            "slip_ineligible_reason": code,
            "excluded_at_regen_time_wat": now.isoformat(),
            "excluded_wall_time_wat": wall.isoformat(),
            "evaluated_families": {},
            "data_citations": [],
            "preview_note": "Not publicly available",
            "score_breakdown": {"data": 0.0},
            "restored_missing_kicked_off": code == "kicked_off",
            "restored_missing_excluded": True,
        }
        if _bp is not None:
            probe = dict(fixture)
            _bp.stamp_placeholder(probe)
            for key in ("placeholder_id",
                        "placeholder_bindable_markets",
                        "placeholder_markets_bind"):
                if key in probe:
                    row[key] = probe[key]
        restored.append(row)
        have.add(event_id)
    return restored


def bind_double_chance_cover_generation(rows, generation_id):
    """Bind every Double Chance cover stamp to the generation.

    The cover stamp is written while finals are applied,
    before promotion mints the board generation identity, so
    it can only name its snapshot binding at that point.
    Promotion then stamps the generation on each row. On
    25 Dec 2026 nothing carried that identity into the nested
    stamp, so three Oracle Double Chance finals shipped with
    the interim snapshot binding beside a row generation and
    the validator rightly refused every one. This binds the
    exact promoted generation into every cover stamp on the
    board, beside the snapshot, fixture, outcome and odds the
    stamp already carries. No win and draw split is invented
    and the missing split sentence stays printed. Returns
    how many stamps were bound.
    """
    generation = str(generation_id or "").strip()
    if not generation:
        return 0
    bound = 0
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        stamp = row.get("double_chance_cover")
        if not isinstance(stamp, dict):
            continue
        row["generation_id"] = generation
        stamp["generation_id"] = generation
        stamp["binding"] = "board_generation_and_snapshot"
        bound += 1
    return bound


def _prob(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 1:
        number /= 100.0
    return min(0.99, max(0.01, number))


def _banned(market, outcome):
    return arbiter_card.is_banned_leg(
        {"market_name": market or "", "specifier": "", "outcome": outcome or ""})


def candidates(row):
    out = []
    for family, item in (row.get("evaluated_families") or {}).items():
        if not isinstance(item, dict):
            continue
        line = item.get("best_line")
        if not isinstance(line, dict):
            continue
        market, outcome = line.get("market"), line.get("outcome")
        odds, prob = line.get("odds"), _prob(line.get("confidence") or line.get("raw_prob"))
        if not market or not outcome or not odds or not prob:
            continue
        if _banned(market, outcome):
            continue
        out.append({
            "family": family, "market": market,
            "specifier": str(line.get("specifier") or ""),
            "outcome": str(outcome), "odds": float(odds),
            "probability": prob,
            "combined_score": float(line.get("combined_score") or 0),
            "implied_prob": _prob(line.get("implied_prob")) or min(0.99, 1 / float(odds)),
            "reason": item.get("reason") or "",
        })
    return out


def _exact(candidate, offered):
    """Reprice a candidate at offered odds, or return None.

    A missing-confidence pick prices at the implied chance of the
    final signed odds, so repricing recomputes its probability.
    A measured probability never recomputes: the market moving
    does not change what the analysis measured.
    """
    key = (candidate["market"], candidate["specifier"], candidate["outcome"])
    if key in offered:
        return _repriced(candidate, offered[key])
    # Story pick may omit specifier. Match exact market and outcome
    # only when one offered row carries that pair. Never guess a line.
    matches = [(spec, odds) for (market, spec, outcome), odds in offered.items()
               if market == candidate["market"] and outcome == candidate["outcome"]]
    if len(matches) == 1:
        return _repriced(dict(candidate, specifier=matches[0][0]),
                         matches[0][1])
    return None


def _repriced(candidate, odds):
    """Candidate at new odds with fallback probability repriced."""
    out = dict(candidate, odds=odds,
               implied_prob=min(0.99, 1 / float(odds)))
    if out.get("probability_source") == "implied_fallback":
        out["probability"] = out["implied_prob"]
    return out


def _confidence_or_implied(value, odds):
    """Measured probability and source, or implied fallback.

    Missing or unreadable confidence must never invent one half:
    the pick prices at its own implied chance and stamps
    implied_fallback so scoring can split it from measured picks.
    """
    measured = _prob(value)
    if measured is None:
        return min(0.99, 1 / float(odds)), "implied_fallback"
    return measured, "verdict"


def goat_pick(row, cands, offered):
    picks = []
    if row.get("market") and row.get("outcome") and row.get("odds"):
        row_prob, row_source = _confidence_or_implied(
            row.get("confidence"), row["odds"])
        picks.append({"family": row.get("market_family") or "goat",
                      "market": row["market"],
                      "specifier": str(row.get("specifier") or ""),
                      "outcome": str(row["outcome"]),
                      "odds": float(row["odds"]),
                      "probability": row_prob,
                      "probability_source": row_source,
                      "combined_score": 100.0,
                      "implied_prob": _prob(row.get("implied_prob")) or min(0.99, 1 / float(row["odds"])),
                      "reason": row.get("decision_reason") or "GOAT final selection."})
    story = row.get("story_pick") or {}
    if story.get("market") and story.get("outcome") and story.get("odds"):
        story_prob, story_source = _confidence_or_implied(
            story.get("confidence"), story["odds"])
        picks.append({"family": story.get("family") or "story",
                      "market": story["market"], "specifier": "",
                      "outcome": str(story["outcome"]),
                      "odds": float(story["odds"]),
                      "probability": story_prob,
                      "probability_source": story_source,
                      "combined_score": float(story.get("arbitration_score") or 0),
                      "implied_prob": min(0.99, 1 / float(story["odds"])),
                      "reason": "GOAT story pick %s." % (story.get("story") or "")})
    picks.extend(sorted(cands, key=lambda c: -c["combined_score"]))
    pivot_from = None
    for pick in picks:
        if _banned(pick.get("market"), pick.get("outcome")):
            # Banned direction never stands as a card. Pivot to
            # the next exact candidate instead of crashing the
            # whole board on one fixture. The pivot is recorded
            # on the chosen pick, never silent: a banned read
            # that disappears without a record is how the
            # Dodoma shape reached a final unnoticed.
            if pivot_from is None:
                pivot_from = {
                    "market_name": pick.get("market"),
                    "specifier": str(pick.get("specifier") or ""),
                    "outcome": pick.get("outcome")}
            continue
        exact = _exact(pick, offered)
        if exact and not _banned(exact["market"],
                                 exact["outcome"]):
            if pivot_from is not None:
                exact = dict(exact, pivot_from=pivot_from)
            return exact
    return None


def _raw_markets(event, cands):
    markets = []
    source = ((event.get("odds") or {}).get("markets")
              or event.get("listing_markets") or [])
    for market in source:
        outcomes = market.get("outcomes") or {}
        rows = []
        if isinstance(outcomes, dict):
            rows = [{"outcome": str(k), "odds": float(v)}
                    for k, v in outcomes.items()
                    if isinstance(v, (int, float)) and v > 1]
        elif isinstance(outcomes, list):
            rows = [{"outcome": str(o.get("outcome") or o.get("name")),
                     "odds": float(o["odds"])} for o in outcomes
                    if isinstance(o, dict) and isinstance(o.get("odds"), (int, float))
                    and o["odds"] > 1]
        if market.get("name") and rows:
            specifier = str(market.get("specifier") or "")
            if "X.5" in str(market["name"]) and not specifier:
                # Template market with no specifier in the payload:
                # the description carries the line, for example
                # name "Both Halves Under X.5" with description
                # "Both Halves Under 1.5" is total=1.5. Without
                # this the exact leg identity can never resolve.
                _line = re.search(
                    r"(\d+(?:\.\d+)?)\s*$",
                    str(market.get("desc") or ""))
                if _line:
                    specifier = "total=%s" % _line.group(1)
            markets.append({"id": str(market.get("id")
                                      or market.get("market_id")
                                      or ""),
                            "market_name": str(market["name"]),
                            "specifier": specifier,
                            "outcomes": rows})
    if markets:
        return markets
    # Slim bucket fallback: exact candidate legs only, named as such.
    by_market = {}
    for cand in cands:
        by_market.setdefault((cand["market"], cand["specifier"]), []).append(
            {"outcome": cand["outcome"], "odds": cand["odds"]})
    return [{"market_name": k[0], "specifier": k[1], "outcomes": v}
            for k, v in by_market.items()]


def _coverage(row):
    """GOAT coverage from the GOAT verdict row only."""
    data = row.get("data_score_published") or row.get("data_score") or 50
    base = min(1.0, max(0.0, float(data) / 100.0))
    families = row.get("evaluated_families") or {}
    priced = sum(1 for v in families.values()
                 if isinstance(v, dict) and v.get("best_line"))
    return {
        "form": base,
        "markets": min(1.0, priced / 12.0) if families else 0.0,
        "xg": 1.0 if row.get("xg_present") else 0.0,
        "weather": 1.0 if row.get("weather_present") else 0.0,
        "elo": 1.0 if row.get("elo_present") else base / 2,
        "news": 1.0 if row.get("news_rows_verified") else 0.0,
    }


def _data_score(row):
    for key in ("data_score_published", "story_data_100",
                "data_score"):
        value = row.get(key)
        if isinstance(value, (int, float)) \
                and not isinstance(value, bool):
            return float(value)
    return None


def _thin(row, event, coverage):
    """Thin truth from the verdict data score and tier first.

    Replacement board audit, 21 December 2026: a coverage mean
    that counted missing expected goals, weather and news as
    zero dragged a fixture with a data score of ninety out of
    one hundred and a full tier into thin. Twenty of thirty five
    future finals were falsely thin. The verdict score and tier
    are the truth. The coverage mean is only a fallback when no
    score, tier or thin stamp was recorded.
    """
    score = _data_score(row)
    tier = str(row.get("data_tier") or "").lower()
    if score is not None:
        return score < 40.0
    if tier in ("thin", "full"):
        return tier == "thin"
    if isinstance(row.get("thin_data"), bool):
        return row["thin_data"]
    if row.get("listing_only"):
        return True
    if row.get("stats_enriched") is False:
        return True
    if event is not None and not event.get("stats") and \
            not row.get("evaluated_families"):
        return True
    if coverage and sum(coverage.values()) / len(coverage) < 0.4:
        return True
    return False


def _odds_age(row, evidence, now_ts):
    for value in (evidence.get("odds_age_s"), row.get("odds_age_s")):
        if isinstance(value, (int, float)):
            return max(0.0, float(value))
    stamp = evidence.get("odds_retrieved_at") or row.get("odds_retrieved_at")
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WAT)
    return max(0.0, now_ts - parsed.timestamp())


def _bucket_event(row, event, raw_markets):
    """One bucket event for the card producers.

    The acquired event travels as acquired, with its native
    statistics blocks, so Oracle exactly as imported reads the same
    frozen bucket GOAT read. Only a run folder with no event markets
    falls back to a slim event built from the exact candidate legs,
    and that slim shape is named on the event itself.
    """
    markets = ((event.get("odds") or {}).get("markets")
               or event.get("listing_markets"))
    if event and markets:
        out = dict(event)
        out["eventId"] = str(row["eventId"])
        if not out.get("home"):
            out["home"] = row.get("home")
        if not out.get("away"):
            out["away"] = row.get("away")
        if not (out.get("kickoff") or out.get("kickoff_wat")
                or out.get("kickoff_utc")):
            kickoff = _kickoff(row)
            out["kickoff_wat"] = kickoff.isoformat() if kickoff else None
        if not out.get("league"):
            out["league"] = row.get("league")
        return out
    return {
        "eventId": str(row["eventId"]),
        "home": row.get("home") or "Home",
        "away": row.get("away") or "Away",
        "kickoff_wat": (_kickoff(row).isoformat()
                        if _kickoff(row) else None),
        "league": row.get("league"),
        "listing_only": True,
        "odds": {"markets": [
            {"id": market.get("id") or "",
             "name": market["market_name"],
             "specifier": market["specifier"],
             "outcomes": {outcome["outcome"]: outcome["odds"]
                          for outcome in market["outcomes"]}}
            for market in raw_markets]},
    }


def _bucket_verdict(row, pick, now_ts):
    """The GOAT verdict as the card producers read it.

    The analysis pick is the exact GOAT pick for this fixture, even
    behind a No bet board gate. Coverage and honesty are GOAT
    values from the GOAT row only. Nothing here is copied onto the
    Oracle card, because the Oracle producer never reads this
    verdict.
    """
    coverage = _coverage(row)
    verdict = dict(row)
    verdict["analysis_pick"] = {
        "market": pick["market"], "specifier": pick["specifier"],
        "outcome": pick["outcome"], "odds": pick["odds"],
        "confidence": round(pick["probability"] * 100, 2),
        "probability_source": pick.get("probability_source"),
        "family": pick.get("family"),
        "pivot_from": pick.get("pivot_from"),
    }
    verdict["no_bet"] = row.get("verdict") != "SELECTION"
    verdict["no_bet_reason_code"] = row.get("no_bet_reason_code")
    verdict["coverage"] = coverage
    if coverage:
        verdict["honesty_prior"] = round(
            sum(coverage.values()) / len(coverage), 4)
    age = _odds_age(row, {}, now_ts)
    if age is not None:
        verdict["odds_age_s"] = age
    story = row.get("story_pick") or {}
    if story.get("story"):
        verdict["story"] = story["story"]
    return verdict


_DC_KEYS = {"home or draw": "1X", "1x": "1X", "1 or x": "1X",
            "home or away": "12", "12": "12", "1 or 2": "12",
            "draw or away": "X2", "x2": "X2", "x or 2": "X2"}


def _infer_family(market, outcome):
    """Canonical family for a market and outcome, or None.

    The one merge inference every board surface reads. A market
    with no canonical family returns None. No family is invented
    for it, because a guessed asian_handicap stamp on a Double
    Chance or Multiscores leg priced a push split that does not
    exist and hid the Double Chance pricing rule on the
    24 December 2026 main board.
    """
    try:
        import goat_merge
        return goat_merge._infer_family(market, outcome)
    except Exception:
        return None


def _dc_cover_odds_match(row):
    """Whether the DC triple cover odds are the shipped odds.

    True only when the margin removed method stands, the
    triple carries the shipped cover, and its odds match the
    shipped odds within half a cent, the odds tolerance the
    validator already uses for a stamped final price. False
    only on a proven mismatch. None when the row carries no
    margin removed claim or no triple cover to judge, so a
    leftover triple beside another method is never judged.
    A triple priced at another cover price proves the fair
    chance of that price, never of the shipped pick.
    """
    if not isinstance(row, dict) or row.get(
            "devig_method_live") != "dc_margin_removed":
        return None
    triple = row.get("dc_odds")
    if not isinstance(triple, dict):
        return None
    cover = {"home or draw": "1X", "1x": "1X", "1 or x": "1X",
             "home or away": "12", "12": "12", "1 or 2": "12",
             "draw or away": "X2", "x2": "X2",
             "x or 2": "X2"}.get(
                 str(row.get("outcome") or "").strip().lower())
    if cover is None or cover not in triple:
        return None
    shipped = row.get("odds")
    cover_odds = triple.get(cover)
    if isinstance(shipped, bool) or isinstance(cover_odds, bool) \
            or not isinstance(shipped, (int, float)) \
            or not isinstance(cover_odds, (int, float)):
        return False
    return abs(float(cover_odds) - float(shipped)) <= 0.005


def _clear_stale_devig(row):
    """Clear de-vig proof that names a different pick.

    The de-vig key binds market, outcome, market identifier,
    specifier and odds. When the Arbiter final replaces the
    board leg, or restamps its odds or identifier, the board
    leg key and method describe a superseded pick. Fifty one
    gen1217 replay2 verdicts shipped that stale key beside
    the final and failed validator R33. Cleared is honest.
    A later reprice may stamp proof for the shipped pick.
    Returns True when stale proof was cleared.
    """
    key = row.get("devig_pick_key") if isinstance(row, dict) \
        else None
    if not isinstance(key, (list, tuple)) or len(key) != 5:
        return False
    want = [str(row.get(field) or "") for field in
            ("market", "outcome", "market_id",
             "specifier")] + [row.get("odds")]
    if list(key) == want \
            and _dc_cover_odds_match(row) is not False:
        return False
    # A Double Chance claim already priced from the actual
    # triple margin removed is proven proof for the shipped
    # cover, even when the key still names the superseded
    # board leg: the repair priced the final before the
    # market identifier restamp below. Fifteen gen1217
    # replay3 covers carried dc_odds and the exact margin
    # removed implied, and clearing the method failed R33
    # on a priced claim. Restamp the key to the shipped
    # pick only when the triple proves the implied within
    # the validator tolerance and its cover odds are the
    # shipped odds within half a cent. A triple priced at
    # another cover price proves that price, not this pick.
    # Anything else clears below,
    # exactly as before. Oracle slipPolicy carries the
    # de-vigged fair chance when known and null when not;
    # proven fair proof stands, unproven never does.
    if row.get("devig_method_live") == "dc_margin_removed":
        try:
            import goat_pricing as _gp
            _triple = row.get("dc_odds") or {}
            _fair = _gp.dc_margin_removed_implied(
                _triple["1X"], _triple["12"], _triple["X2"])
            _cover = _gp._DC_OUTCOME_KEY.get(
                str(row.get("outcome") or "").strip().lower())
            _implied = row.get("implied_prob")
            if _cover and _dc_cover_odds_match(row) is True \
                    and isinstance(_implied, (int, float)) \
                    and not isinstance(_implied, bool) and abs(
                        float(_implied)
                        - _fair[_cover] * 100.0) <= 0.15:
                row["devig_pick_key"] = want
                row.pop("devig_stale_cleared", None)
                row.pop("devig_fallback", None)
                row.pop("devig_partition", None)
                return False
        except Exception:
            pass
    row.pop("devig_pick_key", None)
    row.pop("devig_fallback", None)
    row.pop("devig_partition", None)
    row["devig_method_live"] = None
    row["devig_stale_cleared"] = "pick changed at Arbiter final"
    return True


def _event_dc_triple(event):
    """Actual Double Chance odds triple from the event markets."""
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    for market in markets:
        if not isinstance(market, dict):
            continue
        name = str(market.get("desc") or market.get("name")
                   or market.get("market_name") or "").strip().lower()
        if name != "double chance":
            continue
        triple = {}
        outcomes = market.get("outcomes") or []
        if isinstance(outcomes, dict):
            outcomes = [{"outcome": name, "odds": odds}
                        for name, odds in outcomes.items()]
        for outcome in outcomes:
            if not isinstance(outcome, dict):
                continue
            key = _DC_KEYS.get(str(
                outcome.get("desc") or outcome.get("outcome")
                or outcome.get("name") or "").strip().lower())
            odds = outcome.get("odds")
            if key and isinstance(odds, (int, float)) \
                    and not isinstance(odds, bool) and odds > 1:
                triple[key] = float(odds)
        if len(triple) == 3:
            return triple
    return None


def _dc_cover_record(row):
    """Double Chance triple and model split from the row record.

    The evaluated family reason records every cover with its
    odds and model probability, for example DC X2 at odds 1.10
    with probability 85.0 percent. The three covers give the
    home, draw and away model split by plain arithmetic. This
    is a carry from the record that lawfully holds it, never a
    split invented to satisfy a check. Returns a dict with any
    of triple, home, draw and away that the record proves.
    """
    fams = row.get("evaluated_families") or {}
    rec = fams.get("double_chance") if isinstance(fams, dict) \
        else None
    reason = str((rec or {}).get("reason") or "")
    covers = {}
    triple = {}
    for key, odds, prob in re.findall(
            r"DC (1X|12|X2) @([0-9]+(?:\.[0-9]+)?) "
            r"P ([0-9]+(?:\.[0-9]+)?)%", reason):
        covers[key] = float(prob) / 100.0
        triple[key] = float(odds)
    out = {}
    if len(triple) == 3:
        out["triple"] = triple
    if len(covers) == 3:
        home = (covers["1X"] + covers["12"] - covers["X2"]) / 2.0
        draw = covers["1X"] - home
        away = covers["X2"] - draw
        if all(0.0 <= value <= 1.0
               for value in (home, draw, away)):
            out.update(home=home, draw=draw, away=away)
    return out


def _enrich_card(card, row, event, pick, now_ts):
    """Joining metadata the board surfaces read from the final pick.

    Thin truth, the data tier, the market family, the evidence
    source and the odds age describe the fixture and the chosen
    leg. They are stamped here in one place for both cards. The
    engine evidence, coverage, audit and rationale on each card
    stay exactly as that engine producer made them.
    """
    core = card.setdefault("core", {})
    coverage = _coverage(row)
    thin = _thin(row, event, coverage)
    core["thin_data"] = thin
    core["data_tier"] = "thin" if thin else "full"
    if card.get("engine") == "goat":
        core["market_family"] = pick.get("family")
        core["evidence_source"] = "goat_verdict"
        if not isinstance(core.get("slip_score"), (int, float)):
            score = row.get("combined_score")
            if isinstance(score, (int, float)):
                core["slip_score"] = score
        leg = card.get("leg") or {}
        def _norm(value):
            return " ".join(str(value or "").split()).lower()
        def _spec(value):
            text = str(value or "").strip().lower()
            return text.rsplit("=", 1)[1].strip() if "=" in text else text
        card_id = (_norm(leg.get("market_name") or leg.get("market")),
                   _spec(leg.get("specifier")),
                   _norm(leg.get("outcome")))
        if row.get("market") and row.get("outcome"):
            row_id = (_norm(row.get("market")),
                      _spec(row.get("specifier")),
                      _norm(row.get("outcome")))
        else:
            book = row.get("bookAs") if isinstance(
                row.get("bookAs"), dict) else {}
            row_id = (_norm(book.get("market_name")),
                      _spec(book.get("specifier")),
                      _norm(book.get("selection_desc")))
        same_leg = bool(card_id[0] and card_id[2]
                        and card_id == row_id)
        pivoted = bool(leg.get("pivoted") or core.get("pivot_record")
                       or card.get("pivot_from"))
        def _num(value):
            return (isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and value == value
                    and abs(float(value)) != float("inf"))
        if pivoted or not same_leg:
            # The whole atomic triple clears together. The
            # Arbiter live stamp recomputes it from the exact
            # card leg probability and odds, never this row.
            for _key in ("lower_bound_ev", "lb_ev", "lb_basis",
                         "p_push", "p_push_pct", "lb_chance",
                         "lb_sd", "lb_shrink_weight",
                         "lb_rank_score"):
                core[_key] = None
        elif not _num(core.get("lower_bound_ev")) and _num(
                row.get("lb_ev")):
            basis = row.get("lb_basis")
            push = row.get("p_push")
            core["lower_bound_ev"] = row["lb_ev"]
            core["lb_ev"] = row["lb_ev"]
            core["lb_basis"] = basis if isinstance(basis, str) else None
            core["p_push"] = push if _num(push) else None
    else:
        # Oracle story codes (RESULT_HANDICAP, TEAM_GOALS) are not
        # canonical market families. Stamping one as market_family
        # failed checklist an-checklist on the 23 Dec 2026 revised
        # board, because the coverage register only knows canonical
        # families. Infer the canonical family from the chosen leg
        # market and outcome, exactly as merge does for GOAT picks.
        leg = card.get("leg") or {}
        # The card leg names its market market_name. Reading a
        # plain market key here always missed, so every Oracle
        # leg fell through to the story code guess and Double
        # Chance, Multiscores and both halves No legs were all
        # stamped asian_handicap on 24 December 2026. Infer
        # from the real market name. A market with no canonical
        # family keeps a plain None stamp. It never takes a
        # guessed family, because the family decides push and
        # Double Chance pricing on every later surface.
        family = _infer_family(
            leg.get("market_name") or leg.get("market"),
            leg.get("outcome"))
        if family is None:
            family = {
                "TEAM_GOALS": "team_totals",
                "GOALS": "totals",
                "CORNERS": "corners",
                "HALVES": "halves",
            }.get(str(core.get("story_code") or "").upper())
        core["market_family"] = family
        if family == "double_chance":
            triple = _event_dc_triple(event)
            if triple:
                core["dc_odds"] = triple
        core["evidence_source"] = "oracle_imported"
    age = _odds_age(row, {}, now_ts)
    if age is not None:
        core["odds_age_s"] = age
    return card


def _write_json(path, document):
    """Atomic JSON write: readers never see a half written board."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(document, fh, ensure_ascii=False)
    os.replace(tmp, path)


def run_names(early=False):
    """Canonical and sidecar file names for one pipeline pass.

    The main pass promotes into verdicts.json and slips.json. The
    early pass promotes into early_verdicts.json and
    early_slips.json in the same tomorrow folder, so it can never
    overwrite or be mistaken for the main board. Sidecars carry
    the same prefix for the same reason.
    """
    prefix = "early_" if early else ""
    return {
        "verdicts": prefix + "verdicts.json",
        "slips": prefix + "slips.json",
        "pre": prefix + "verdicts_pre_arbiter.json",
        "record": prefix + "arbiter_record.json",
        "verdicts_sidecar": prefix + "verdicts_arbiter.json",
        "slips_sidecar": prefix + "slips_arbiter.json",
        "judge_ledger": prefix + "judge_ledger.json",
        "events": ((prefix + "events.json", "events.json")
                   if early else ("events.json",)),
        "enrichment": ((prefix + "enrichment_v2.json",
                        "enrichment_v2.json")
                       if early else ("enrichment_v2.json",)),
    }


def _first_existing(run_dir, names):
    for name in names:
        path = os.path.join(run_dir, name)
        if os.path.exists(path):
            return path
    return None


def _source_envelope(run_dir, early=False):
    """The pre-Arbiter verdict envelope, and whether it was kept.

    After promotion the canonical verdicts file holds Arbiter
    finals. A rerun must rebuild from the kept pre-Arbiter source,
    or the GOAT card would be built from the Arbiter final and the
    two engine cards would collapse into one. A promoted board
    with no kept source fails closed by name.

    Promotion is proven by the top-level arbiter_promoted flag
    this producer stamps in the same atomic write as the finals,
    or by an Arbiter stamp on a row that is not an early
    carryover row. merge_main appends the early pass verdicts
    as-is with early_pass_done set, so early Arbiter stamps ride
    into an unpromoted main envelope (24 Dec 2026: two stamped
    early rows, no flag, no main sidecars, and this check stopped
    the pipeline). Those stamps prove early promotion only, never
    main promotion. Verifier labels and partial sidecars from a
    faulted attempt prove nothing either: sidecars are written
    before promotion, so the canonical envelope alone decides.
    """
    names = run_names(early)
    with open(os.path.join(run_dir, names["verdicts"]),
              encoding="utf-8") as fh:
        canonical = json.load(fh)
    rows = _rows(canonical, "verdicts")
    promoted = bool(
        isinstance(canonical, dict)
        and canonical.get("arbiter_promoted")) or any(
            isinstance(row.get("arbiter"), dict)
            and not row.get("early_pass_done") for row in rows)
    if not promoted:
        return canonical, False
    pre_path = os.path.join(run_dir, names["pre"])
    if not os.path.exists(pre_path):
        raise ValueError(
            "%s already holds Arbiter finals and %s is missing, "
            "so the GOAT source board cannot be rebuilt honestly"
            % (names["verdicts"], names["pre"]))
    with open(pre_path, encoding="utf-8") as fh:
        return json.load(fh), True


def held_judge_census_consumer(result):
    """Consume the held present-class census before any claim.

    Unknown above zero refuses by name. Present classes, the
    uncovered list, audit state, decided carrier identities,
    disjoint degraded and decided counts, audit due bounds,
    uncovered names, gap class, ruling coverable, and the
    non-audit proof field recompute from the class counts, so
    a stated empty uncovered list beside a gap, a stated proof
    beside degraded rows, or a forged ruling field refuses
    instead of printing coverage. A fixtures key present
    beside the census must be a list and recompute from its
    records even when empty. Degraded fallback is
    never judge approval. Audit absence stays separate: this
    consumer records no ruling. A coherent census is stamp shape
    only and never proves a model ran.
    """
    result = result if isinstance(result, dict) else {}
    summary = result.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    contract = result.get("judge_contract")
    contract = contract if isinstance(contract, dict) else {}
    census = summary.get("judge_present_class_census")
    contract_census = contract.get("judge_present_class_census")
    if census is not None and contract_census is not None \
            and census != contract_census:
        raise ValueError(
            "held judge census refused: "
            "judge_present_class_census summary and contract differ")
    if census is None:
        census = contract_census
    if census is None:
        line = ("judge: degraded deterministic fallback, checker "
                "absent in held mode, census absent, present-class "
                "coverage unproven, not judge approval")
        return {
            "schema": "held-judge-census-consumer-v1",
            "state": "absent", "coverage_claim": "unproven",
            "judge_approval": False,
            "degraded_is_judge_approval": False,
            "audit_ruling_recorded": False, "judge_line": line}
    if not isinstance(census, dict) or census.get("schema") != \
            "arbiter-judge-present-class-census-v2":
        raise ValueError(
            "held judge census refused: judge_present_class_census "
            "schema is not arbiter-judge-present-class-census-v2")

    def count(field):
        value = census.get(field)
        if isinstance(value, bool) or not isinstance(value, int) \
                or value < 0:
            raise ValueError(
                "held judge census refused: %s is not an exact "
                "non-negative count" % field)
        return value

    counts = {field: count(field) for field in (
        "routed", "model_decided", "degraded", "unknown",
        "producer_fault", "audit_due", "audit_denominator",
        "duplicate_event_rows", "invalid_event_id_rows",
        "distinct_decided_fixtures")}
    if counts["unknown"]:
        raise ValueError(
            "held judge census refused: unknown_rows_present, "
            "unknown %s, coverage claim blocked" % counts["unknown"])
    if counts["duplicate_event_rows"] \
            or counts["invalid_event_id_rows"]:
        raise ValueError(
            "held judge census refused: duplicate or invalid "
            "event rows beside unknown zero do not recompute")
    if "fixtures" in result:
        fixtures = result.get("fixtures")
        if not isinstance(fixtures, list):
            raise ValueError(
                "held judge census refused: fixtures beside "
                "census is not a list of fixture records")
        records = []
        for fixture in fixtures:
            record = fixture.get("record") \
                if isinstance(fixture, dict) else None
            if not isinstance(record, dict):
                raise ValueError(
                    "held judge census refused: fixture record "
                    "missing beside census")
            records.append(record)
        if arbiter_core.present_class_census(records) != census:
            raise ValueError(
                "held judge census refused: census does not "
                "recompute from fixture records")
    if counts["model_decided"] != counts["distinct_decided_fixtures"]:
        raise ValueError(
            "held judge census refused: model_decided does not "
            "equal distinct_decided_fixtures")
    if counts["degraded"] + counts["model_decided"] \
            > counts["routed"]:
        raise ValueError(
            "held judge census refused: degraded plus "
            "model_decided exceeds routed, the cohorts are "
            "disjoint")
    if counts["audit_due"] > counts["audit_denominator"]:
        raise ValueError(
            "held judge census refused: audit_due exceeds "
            "audit_denominator")
    audit_rate = (round(counts["audit_due"]
                        / counts["audit_denominator"], 6)
                  if counts["audit_denominator"] else None)
    if census.get("audit_rate") != audit_rate:
        raise ValueError(
            "held judge census refused: audit_rate does not "
            "recompute from audit_due and audit_denominator")
    fallbacks = summary.get("deterministic_fallbacks")
    if fallbacks is not None and fallbacks != counts["degraded"]:
        raise ValueError(
            "held judge census refused: deterministic_fallbacks "
            "does not equal census degraded")
    classes = census.get("classes")
    if not isinstance(classes, dict) \
            or set(classes) != set(arbiter_core.JUDGE_TRIGGERS):
        raise ValueError(
            "held judge census refused: classes do not name every "
            "judge trigger class exactly once")
    clean_classes = {}
    for name in arbiter_core.JUDGE_TRIGGERS:
        row = classes.get(name)
        if not isinstance(row, dict):
            raise ValueError(
                "held judge census refused: classes.%s is not a "
                "record" % name)
        present = row.get("present")
        decided = row.get("decided")
        for field, value in (("present", present),
                             ("decided", decided)):
            if isinstance(value, bool) \
                    or not isinstance(value, int) or value < 0:
                raise ValueError(
                    "held judge census refused: classes.%s.%s is "
                    "not an exact non-negative count" % (name, field))
        if decided > present:
            raise ValueError(
                "held judge census refused: classes.%s decided "
                "exceeds present" % name)
        uncovered = bool(present) and not decided
        if row.get("uncovered") is not uncovered:
            raise ValueError(
                "held judge census refused: classes.%s uncovered "
                "does not recompute" % name)
        decided_ids = row.get("decided_event_ids")
        if not isinstance(decided_ids, list) \
                or len(decided_ids) != decided \
                or any(not isinstance(event, str)
                       for event in decided_ids) \
                or len(set(decided_ids)) != len(decided_ids) \
                or any(not event or event == "None"
                       or event != "".join(
                           char for char in event
                           if char != "\u034f"
                           and unicodedata.category(char)
                           != "Cf").strip()
                       for event in decided_ids):
            raise ValueError(
                "held judge census refused: classes.%s "
                "decided_event_ids is not an exact list of "
                "canonical unique identifiers matching decided"
                % name)
        clean_classes[name] = {"present": present,
                               "decided": decided,
                               "decided_event_ids":
                                   list(decided_ids),
                               "uncovered": uncovered}
    carrier_union = set()
    for row in clean_classes.values():
        carrier_union.update(row["decided_event_ids"])
    if len(carrier_union) != counts["distinct_decided_fixtures"] \
            or len(carrier_union) != counts["model_decided"]:
        raise ValueError(
            "held judge census refused: decided carrier union "
            "does not equal distinct_decided_fixtures and "
            "model_decided")
    present_classes = [name for name in arbiter_core.JUDGE_TRIGGERS
                       if clean_classes[name]["present"]]
    absent_classes = [name for name in arbiter_core.JUDGE_TRIGGERS
                      if not clean_classes[name]["present"]]
    uncovered = [name for name in present_classes
                 if name != "agreement_audit_sample"
                 and clean_classes[name]["uncovered"]]
    for field, recomputed in (
            ("present_classes", present_classes),
            ("absent_classes", absent_classes),
            ("uncovered_present_classes", uncovered)):
        if census.get(field) != recomputed:
            raise ValueError(
                "held judge census refused: %s does not recompute "
                "from class counts" % field)
    audit = clean_classes["agreement_audit_sample"]
    audit_present = audit["present"] > 0
    audit_covered = audit["decided"] > 0
    audit_state = ("present_covered" if audit_present and audit_covered
                   else "present_uncovered" if audit_present
                   else "absent")
    if census.get("audit_present") is not audit_present \
            or census.get("audit_covered") is not audit_covered \
            or census.get("audit_proof_state") != audit_state:
        raise ValueError(
            "held judge census refused: audit state does not "
            "recompute from class counts")
    if counts["audit_due"] and not audit_present:
        raise ValueError(
            "held judge census refused: audit_due beside audit "
            "absence does not recompute")
    minimum_three_met = counts["distinct_decided_fixtures"] >= 3
    if census.get("minimum_three_met") is not minimum_three_met:
        raise ValueError(
            "held judge census refused: minimum_three_met does "
            "not recompute")
    proof_met = bool(present_classes) and not uncovered \
        and minimum_three_met and counts["producer_fault"] == 0 \
        and counts["duplicate_event_rows"] == 0 \
        and counts["invalid_event_id_rows"] == 0
    if census.get("non_audit_present_class_proof_met") is not proof_met:
        raise ValueError(
            "held judge census refused: "
            "non_audit_present_class_proof_met does not recompute")
    uncovered_names = list(uncovered)
    if audit_present and not audit_covered:
        uncovered_names.append("agreement_audit_sample")
    if present_classes and not minimum_three_met:
        uncovered_names.append("minimum_three_distinct_decided")
    if counts["producer_fault"]:
        uncovered_names.append("producer_fault_rows_present")
    if census.get("uncovered_names") != uncovered_names:
        raise ValueError(
            "held judge census refused: uncovered_names does "
            "not recompute from class counts")
    if proof_met and audit_present and audit_covered:
        gap_class = "none_audit_covered"
    elif proof_met and not audit_present:
        gap_class = "audit_absence_only"
    elif not present_classes and counts["producer_fault"] == 0:
        gap_class = "no_present_classes"
    else:
        gap_class = "wider_uncovered"
    if census.get("gap_class") != gap_class:
        raise ValueError(
            "held judge census refused: gap_class does not "
            "recompute from class counts")
    ruling_coverable = gap_class == "audit_absence_only"
    if census.get("ruling_coverable") is not ruling_coverable:
        raise ValueError(
            "held judge census refused: ruling_coverable does "
            "not recompute from gap_class")
    if census.get("degraded_wording") != (
            "Degraded deterministic fallback is not judge approval.") \
            or census.get("stamp_shape_only") is not True:
        raise ValueError(
            "held judge census refused: degraded wording or "
            "stamp_shape_only does not match the census contract")
    non_audit_present = [name for name in present_classes
                         if name != "agreement_audit_sample"]
    if not proof_met:
        claim = "unproven"
    elif not non_audit_present:
        claim = "audit_only_non_audit_vacuous"
    elif audit_present and audit_covered:
        claim = "present_classes_including_audit"
    else:
        claim = "non_audit_present_classes_only"
    audit_words = ("audit absent" if not audit_present else
                   "audit covered" if audit_covered else
                   "audit present uncovered")
    line = (
        "judge census held: routed %s, model decided %s, degraded "
        "%s, unknown 0, audit due %s, present classes %s, "
        "uncovered present classes %s, %s, coverage claim %s, "
        "degraded deterministic fallback is not judge approval"
        % (counts["routed"], counts["model_decided"],
           counts["degraded"], counts["audit_due"],
           ", ".join(present_classes) or "none",
           ", ".join(uncovered) or "none", audit_words, claim))
    return {
        "schema": "held-judge-census-consumer-v1",
        "state": "consumed", "routed": counts["routed"],
        "model_decided": counts["model_decided"],
        "degraded": counts["degraded"], "unknown": 0,
        "producer_fault": counts["producer_fault"],
        "audit_due": counts["audit_due"],
        "present_classes": present_classes,
        "absent_classes": absent_classes,
        "uncovered_present_classes": uncovered,
        "classes": clean_classes,
        "distinct_decided_fixtures":
            counts["distinct_decided_fixtures"],
        "minimum_three_met": minimum_three_met,
        "non_audit_present_class_proof_met": proof_met,
        "audit_present": audit_present,
        "audit_covered": audit_covered,
        "audit_proof_state": audit_state,
        "uncovered_names": uncovered_names,
        "gap_class": gap_class,
        "ruling_coverable": ruling_coverable,
        "audit_ruling_recorded": False,
        "coverage_claim": claim, "judge_approval": False,
        "degraded_is_judge_approval": False,
        "stamp_shape_only": True, "judge_line": line}


def held_judge_line(result):
    """Plain held judge line from the consumed census.

    Checker absence is degraded. Unknown census rows refuse
    through the consumer instead of printing a coverage claim.
    """
    return held_judge_census_consumer(result)["judge_line"]


def held_envelope(result):
    """Held envelope stamps over one producer result.

    Codes empty, code count zero, booking false, withheld
    truthful: a held board is withheld from shipping even
    when verification passes, because no Peter lift has
    authorised booking or delivery from held proof. The judge
    census consumer runs first, so unknown rows refuse before
    any held envelope or coverage claim is stamped.
    """
    census_held = held_judge_census_consumer(result)
    envelope = dict(result or {})
    envelope.update({
        "held": True, "codes": [], "code_count": 0,
        "booking_allowed": False, "withheld": True,
        "judge_line": census_held["judge_line"],
        "judge_census_held": census_held,
    })
    contract = dict(envelope.get("judge_contract") or {})
    contract["held_checker_absent"] = True
    contract["judge_line"] = envelope["judge_line"]
    contract["judge_census_held"] = census_held
    envelope["judge_contract"] = contract
    return envelope


def _fact_check_note_stamp(record, safe):
    """Stamp summary and hash only, never the raw note text.

    The core writes fixed plain note strings, but a forged or
    future record could carry arbitrary text, including a
    secret shaped path, and the stamp persists into verdicts.
    The summary derives from the sanitised model flags, so it
    can only ever name a known shape. The hash binds the exact
    note the record carried without copying it, and no reader
    surface needs the raw words.
    """
    record = record if isinstance(record, dict) else {}
    safe = safe if isinstance(safe, dict) else {}
    if safe.get("judge_model_decided") is True:
        summary = "model_fact_check_ran_and_decided"
    elif safe.get("model_fact_check_ran") is True:
        summary = "model_fact_check_ran_but_did_not_decide"
    elif safe.get("judge_degraded") is True:
        summary = ("no_model_fact_check_decided_"
                   "degraded_fallback")
    else:
        summary = "no_model_fact_check_ran"
    note = record.get("model_fact_check_note")
    return {
        "model_fact_check_note_summary": summary,
        "model_fact_check_note_sha256": (
            hashlib.sha256(note.encode()).hexdigest()
            if isinstance(note, str) and note else None),
    }


def _agreement_audit_seed_stamp(record):
    """Validated audit seed provenance for the nested stamp.

    Future records carry the full provenance block from the
    core. The stamp copies only validated known shapes, drops
    the event identifier itself because the verdict row already
    binds the event, and records that the provenance was event
    bound. A frozen record without provenance, or one whose
    block does not validate, stamps missing named and is never
    backfilled from the bucket hash or any later data. Invalid
    values are never echoed into the stamp.
    """
    missing = {"state": "missing_frozen_record_not_backfilled"}
    record = record if isinstance(record, dict) else {}
    block = record.get("agreement_audit_seed")
    if not isinstance(block, dict):
        return missing
    if block.get("state") in (
            "missing_frozen_record_not_backfilled",
            "missing_malformed_fixture_not_backfilled"):
        return {"state": block["state"]}
    rate = block.get("rate")
    bucket = block.get("bucket")
    digest = block.get("seed_sha256")
    sampled = block.get("sampled")
    strong = block.get("strong_agreement")
    audit_due = block.get("audit_due")
    source = block.get("source")
    valid = (
        block.get("formula")
        == arbiter_core.AGREEMENT_AUDIT_SEED_FORMULA
        and block.get("sampler")
        == arbiter_core.AGREEMENT_AUDIT_SAMPLER
        and block.get("mod") == arbiter_core.AGREEMENT_AUDIT_MOD
        and block.get("denominator")
        == arbiter_core.AGREEMENT_AUDIT_DENOMINATOR
        and source in ("explicit_seed", "bucket_hash", "missing")
        and (bucket is None or (isinstance(bucket, int)
                                and not isinstance(bucket, bool)
                                and 0 <= bucket < 10000))
        and (digest is None or (isinstance(digest, str)
                                and re.fullmatch(
                                    r"[0-9a-f]{64}", digest)))
        and (rate is None or (isinstance(rate, (int, float))
                              and not isinstance(rate, bool)
                              and rate == rate
                              and abs(float(rate)) != float("inf")
                              and 0.0 <= float(rate) <= 1.0))
        and isinstance(sampled, bool)
        and isinstance(strong, bool)
        and isinstance(audit_due, bool)
        and audit_due == bool(strong and sampled))
    if not valid:
        return missing
    if source == "missing":
        if bucket is not None or digest is not None \
                or sampled or audit_due \
                or block.get("missing_reason") != \
                "seed_and_bucket_hash_missing":
            return missing
    else:
        if bucket is None or digest is None or rate is None:
            return missing
        if int(digest, 16) % 10000 != bucket:
            return missing
        if sampled != bool(bucket < float(rate) * 10000):
            return missing
    stamp = {
        "formula": block["formula"], "sampler": block["sampler"],
        "bucket": bucket, "source": source,
        "event_bound": bool(
            isinstance(block.get("event_id"), str)
            and block["event_id"].strip()),
        "seed_sha256": digest,
        "rate": float(rate) if rate is not None else None,
        "mod": block["mod"], "sampled": sampled,
        "strong_agreement": strong, "audit_due": audit_due,
        "denominator": block["denominator"],
    }
    if source == "missing":
        stamp["missing_reason"] = block["missing_reason"]
    return stamp


class NeedsOddsRefresh(ValueError):
    """Named preflight stop: selections hold stale or unaged odds.

    Inputs: message plus details with stale count, missing age count,
    oldest age and retrieval stamp, codes zero. Raised before judge
    routing or signing so a stale board can never burn judge spend.
    """

    def __init__(self, details):
        self.details = dict(details)
        self.details.setdefault("codes", 0)
        reason = self.details.get("reason")
        super().__init__(
            "needs_odds_refresh: %d stale selection(s), %d missing "
            "age(s), oldest %.2f hours, retrieved %s%s; codes 0, no "
            "judge spend, no signing"
            % (self.details.get("stale_count", 0),
               self.details.get("missing_age_count", 0),
               self.details.get("oldest_age_hours") or 0.0,
               self.details.get("oldest_odds_retrieved_at"),
               (", threshold fault %s" % reason) if reason else ""))


def odds_refresh_preflight(verdicts, now=None, cfg=None):
    """Check every selection verdict odds age against gate config.

    Mirrors release_gates.slip_leg_violations: age is read from the
    verdict odds_age_hours or derived from its retrieval stamp, and a
    repriced_at_booking or repriced stamp exempts the leg. Age over
    the configured odds_age_slip_reprice_hours threshold, or missing
    age without a reprice stamp, raises NeedsOddsRefresh with named
    counts before any judge routing. Returns a clean report dict.
    """
    import release_gates
    import data_honesty
    if cfg is None:
        cfg = release_gates.load_config()
    thresholds = cfg.get("thresholds") if isinstance(cfg, dict) else None
    thresholds = thresholds if isinstance(thresholds, dict) else {}
    raw_threshold = thresholds.get("odds_age_slip_reprice_hours")
    threshold = None
    threshold_fault = None
    if raw_threshold is None or raw_threshold == "":
        threshold_fault = "threshold_missing"
    elif isinstance(raw_threshold, bool):
        threshold_fault = "threshold_non_numeric"
    elif isinstance(raw_threshold, (int, float)):
        threshold = float(raw_threshold)
        if not (threshold > 0.0) or threshold != threshold \
                or threshold in (float("inf"), float("-inf")):
            threshold_fault = "threshold_not_positive"
    else:
        threshold_fault = "threshold_non_numeric"
    if threshold_fault:
        raise NeedsOddsRefresh({
            "stale_count": 0,
            "missing_age_count": 0,
            "oldest_age_hours": None,
            "oldest_odds_retrieved_at": None,
            "threshold_hours": None,
            "reason": threshold_fault,
            "codes": 0,
        })
    stale_count = 0
    missing_age_count = 0
    oldest_age = None
    oldest_retrieved = None
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        if v.get("repriced_at_booking") or v.get("repriced"):
            continue
        retrieved = v.get("odds_retrieved_at") or (
            (v.get("odds_check") or {}).get("checked_at"))
        age = v.get("odds_age_hours")
        if not isinstance(age, (int, float)) or isinstance(age, bool):
            try:
                age = data_honesty.odds_age_hours(v, now=now)
            except Exception:
                age = None
        if age is None:
            # Legacy rows carry age in seconds, the same field the
            # Arbiter card and producer adapter read.
            age_s = v.get("odds_age_s")
            if isinstance(age_s, (int, float)) \
                    and not isinstance(age_s, bool) and age_s >= 0:
                age = float(age_s) / 3600.0
        if age is None:
            missing_age_count += 1
            continue
        age = float(age)
        if age > threshold:
            stale_count += 1
            if oldest_age is None or age > oldest_age:
                oldest_age = age
                oldest_retrieved = retrieved
    details = {
        "stale_count": stale_count,
        "missing_age_count": missing_age_count,
        "oldest_age_hours": oldest_age,
        "oldest_odds_retrieved_at": oldest_retrieved,
        "threshold_hours": threshold,
        "codes": 0,
    }
    if stale_count or missing_age_count:
        raise NeedsOddsRefresh(details)
    return details


def build(run_dir, now=None, future_only=True, checker=None,
          early=False, board_type=None, held=False):
    """Build the live Arbiter record for one run folder.

    GOAT and Oracle cards come from the card producers in
    arbiter_producers.py over one frozen bucket. Oracle runs
    exactly as imported through the adapter. A judge checker
    injected by the caller decides disagreements. With no judge
    injected, the deterministic fallback decides and the record,
    the summary and the board stamp name that plainly.
    """
    if held and checker is not None:
        raise ValueError(
            "held mode refuses an injected judge checker: "
            "held judgement is deterministic fallback named "
            "degraded, never judge approval")
    now = now or datetime.now(WAT)
    names = run_names(early)
    verdicts, _kept_source = _source_envelope(run_dir, early)
    rows = _rows(verdicts, "verdicts")
    restored = []
    fixtures_path = os.path.join(run_dir, "fixtures.json")
    if os.path.exists(fixtures_path):
        with open(fixtures_path, encoding="utf-8") as fh:
            listed = _rows(json.load(fh), "fixtures")
        # The stated board time sets the exclusion cutoff and
        # the wall clock sets the kicked off or buffer label.
        # Merging the two clocks deleted the buffer fixture
        # and mislabelled the future fixture on 25 Dec 2026.
        restored = restore_missing_kicked_off(
            rows, listed, now, wall_now=datetime.now(WAT))
        if restored:
            rows = list(rows) + restored
    events = {}
    events_path = _first_existing(run_dir, names["events"])
    if events_path:
        with open(events_path, encoding="utf-8") as fh:
            for event in _rows(json.load(fh), "events"):
                events[str(event.get("eventId"))] = event
    buffer_exclusions = []
    if future_only:
        # Lane 213: never sign inside the thirty minute buffer.
        selected, buffer_exclusions = bookable_rows(rows, now)
    else:
        selected = list(rows)
    selected.sort(key=lambda r: _kickoff(r) or now)
    # GP Fix 1: fail fast named before any judge routing or signing
    # when a selection carries stale odds or missing age with no
    # reprice stamp. One threshold definition, gate_config.
    # Simulated fixtures are banned before judging, so they are
    # excluded here and recorded below as srl_simulated skips.
    real_selected = [
        row for row in selected
        if not str(row.get("eventId") or "").startswith(
            "sr:match:11111111")
        and not (is_simulated_fixture(row) or is_simulated_fixture(
            events.get(str(row["eventId"]), {})))]
    odds_refresh_preflight(real_selected, now=now)
    bucket_events, bucket_verdicts, prepared, skipped = [], [], [], []
    for row in selected:
        event = events.get(str(row["eventId"]), {})
        if str(row.get("eventId") or "").startswith(
                "sr:match:11111111"):
            # Phantom placeholder: no Sportradar record, never
            # signed, priced markets and stamps notwithstanding.
            skipped.append({
                "event_id": str(row["eventId"]),
                "reason": "phantom_11111111: Placeholder "
                          "11111111 eventId with no Sportradar "
                          "record, excluded from Arbiter"})
            continue
        if is_simulated_fixture(row) or is_simulated_fixture(event):
            # Peter: Simulated Reality fixtures are not real and
            # are banned. Arbiter never chooses a pick for one.
            skipped.append({
                "event_id": str(row["eventId"]),
                "reason": "srl_simulated: Simulated fixture (SRL), "
                          "excluded from Arbiter by the standing "
                          "guard"})
            continue
        cands = candidates(row)
        raw = _raw_markets(event, cands)
        if not raw:
            skipped.append({
                "event_id": str(row["eventId"]),
                "reason": "no exact offered markets in the run folder"})
            continue
        offered = {(m["market_name"], m["specifier"], o["outcome"]): o["odds"]
                   for m in raw for o in m["outcomes"]}
        pick = goat_pick(row, cands, offered)
        if pick is None:
            skipped.append({
                "event_id": str(row["eventId"]),
                "reason": "GOAT supplied no exact analysis pick, so "
                          "no card pair can be built honestly"})
            continue
        bucket_events.append(_bucket_event(row, event, raw))
        bucket_verdicts.append(
            _bucket_verdict(row, pick, now.timestamp()))
        prepared.append((row, event, pick))
    if not prepared:
        skipped_text = "; ".join(
            "%s %s" % (row.get("event_id"), row.get("reason"))
            for row in skipped)
        raise ValueError(
            "no future fixture with an exact GOAT pick"
            + ("; skipped: " + skipped_text if skipped_text
               else ""))
    packet = arbiter_producers.build_bucket(
        bucket_events, bucket_verdicts, now.isoformat())
    bundle = arbiter_producers.build_live_bundle(
        packet, now.timestamp(), booking_ts=now.timestamp(),
        board_id="arbiter-live-%s" % now.strftime("%Y-%m-%d"))
    by_id = {str(row["eventId"]): (row, event, pick)
             for row, event, pick in prepared}
    for card in bundle["goat_cards"] + bundle["oracle_cards"]:
        row, event, pick = by_id[str(card["event_id"])]
        _enrich_card(card, row, event, pick, now.timestamp())
    result = arbiter_live.run_live(bundle, checker=checker)
    result["future_fixtures"] = len(prepared)
    result["buffer_exclusions"] = buffer_exclusions
    # One name, one meaning, lane 229: producer_skipped holds
    # producer skips only. Buffer exclusions ride their own
    # field above and are never folded into the skip count.
    result["producer_skipped"] = skipped
    result["restored_missing_kicked_off"] = [
        row["eventId"] for row in restored]
    result["generated_at_wat"] = now.isoformat()
    result["oracle_contract"] = {
        "engine_version": arbiter_producers.ORACLE_VERSION,
        "copied_producer_cards": sum(
            1 for fixture in result["fixtures"]
            if (fixture["oracle_card"].get("core") or {}).get(
                "engine_version")
            == "copied-producer-not-oracle-import"),
        "oracle_picks": result["summary"]["oracle_picks"],
        "oracle_no_picks": result["summary"]["oracle_no_picks"],
    }
    _checker_attrs = arbiter_core.identity_attributes(checker)
    _checker_declared = arbiter_core.collect_declared_identity(
        _checker_attrs)
    _checker_identity_bad = _checker_declared["overflow"] or any(
        arbiter_core.is_deepseek_text(value)
        for values in (_checker_declared["provider"],
                       _checker_declared["route"],
                       _checker_declared["model"])
        for value in values) or any(
        len({str(value) for value in values}) > 1
        for values in (_checker_declared["provider"],
                       _checker_declared["route"],
                       _checker_declared["model"]))
    def _single(values):
        distinct = {str(value) for value in values}
        return next(iter(distinct)) if len(distinct) == 1 else None
    _checker_route = (
        None if _checker_identity_bad
        else _single(_checker_declared["route"]))
    _checker_provider = (
        None if _checker_identity_bad
        else _single(_checker_declared["provider"]))
    _checker_model = (
        None if _checker_identity_bad
        else _single(_checker_declared["model"]))
    _records = [
        fixture.get("record") or {}
        for fixture in result.get("fixtures") or []
        if isinstance(fixture, dict)]
    _token_pass_purchased = \
        arbiter_core.token_pass_purchase_state(_records)
    result["judge_contract"] = {
        "checker_injected": checker is not None,
        # Reader allowlists live in arbiter_core beside the
        # route and provider whitelists, so a dark route added
        # there is named here and in the report disclosure
        # without a second list to drift. Naming is not
        # enabling: Claude and Vercel stay dark until Peter
        # approves connection and exact cost.
        "checker_route": _checker_route if _checker_route in
        arbiter_core.JUDGE_READER_ROUTES else None,
        "checker_provider": _checker_provider
        if _checker_provider in
        arbiter_core.JUDGE_READER_PROVIDERS else None,
        "checker_intended_model": _checker_model
        if _checker_model == "Kimi K3.1 Pro" or (
            isinstance(_checker_model, str)
            and arbiter_core._safe_judge_model(_checker_model)
            is not None
            and all(ch.isalnum() or ch in "._-"
                    for ch in _checker_model)) else None,
        "intended_launch_judge": "Kimi K3.1 Pro through Token Pass Plus",
        # True only on an exact Kimi decision. False only on the
        # exact not-purchased gate. None means the stamps do not
        # prove the purchase state either way.
        "token_pass_purchased": _token_pass_purchased,
        "deepseek_fallback": False,
        "model_fact_checks_ran":
            result["summary"]["model_fact_checks_ran"],
        "deterministic_fallbacks":
            result["summary"]["deterministic_fallbacks"],
        "fallback_causes":
            result["summary"]["judge_fallback_causes"],
        "judge_census": result["summary"].get("judge_census"),
        "judge_present_class_census":
            result["summary"].get("judge_present_class_census"),
    }
    applied = apply_to_verdicts(result, rows, now=now)
    stamp_board_provenance(applied, now=now, early=early)
    slips_document = {}
    result["repository_slips"] = repository_slips(
        result, applied, now, run_dir=run_dir,
        document=slips_document, early=early,
        board_type=board_type, held=held)
    result["_canonical_slips_document"] = slips_document
    result["slips_source"] = "repository_slip_builder"
    # Reconciliation counted after finals are applied, lane
    # 229: signed selections come from the applied rows, and
    # every choice that did not become one is named. The
    # category census rides the same record, with uncovered
    # reasons read from the slip builder fixture coverage
    # pool record where it named them.
    result["reconciliation"] = reconciliation_record(
        result, applied, rows, selected, skipped,
        buffer_exclusions, future_only=future_only)
    _coverage = (slips_document.get("fixture_coverage")
                 or {})
    _uncovered_reasons = {
        str(entry.get("eventId")): entry.get("reason")
        for entry in _coverage.get("uncovered") or []
        if isinstance(entry, dict)}
    # Native claim rows join the population census beside
    # the GOAT categories, 2 Jan 2027, so a final carried
    # exactly by a native slip reads covered here exactly
    # as the verifier and fresh census read it. Named
    # exception and lawful empty native rows join with
    # their reason, never as silent population.
    _census_categories = dict(
        (result["repository_slips"] or {}).get("categories")
        or {})
    for _entry in (result["repository_slips"] or {}).get(
            "native_categories") or []:
        if isinstance(_entry, dict) and _entry.get("key"):
            _census_categories[str(_entry["key"])] = {
                "legs": _entry.get("legs") or []
                if _entry.get("state") in ("bookable", "alias")
                and not _entry.get("named_exception") else [],
                "empty_reason": _entry.get("reason")
                or _entry.get("empty_reason")}
    result["reconciliation"]["category_population"] = \
        category_population_census(
            _census_categories,
            [row.get("eventId") for row in applied
             if row.get("verdict") == "SELECTION"
             and row.get("arbiter_final") is True],
            uncovered_reasons=_uncovered_reasons,
            builder_status=(result["repository_slips"] or {})
            .get("status"),
            signed_final_identities=[
                row for row in applied
                if row.get("verdict") == "SELECTION"
                and row.get("arbiter_final") is True],
            exact_coverage=slips_document.get(
                "exact_final_coverage"))
    # Board level verification before booking (Peter order,
    # 18:10 West Africa Time on 21 December 2026). Any failure
    # withholds loudly and names the fix. A collapsed board
    # never ships and no code is minted from it.
    try:
        import arbiter_board_verifier
        import board_presentation
        board = board_presentation.board_data(applied, now)
        verdict = arbiter_board_verifier.verify_board(
            applied, arbiter_record=result,
            slips=result["repository_slips"], board_data=board,
            now=now)
    except Exception as exc:  # noqa: BLE001 - fail closed
        verdict = {"ok": False, "withheld": True,
                   "booking_allowed": False,
                   "failures": [{"code": "board_verifier_failed",
                                 "detail": "%s: %s"
                                 % (type(exc).__name__, exc)}],
                   "counts": {},
                   "fix_dispatch": "Fix the board verifier, then "
                                   "rebuild and verify again."}
        board = None
    result["board_verification"] = verdict
    result["exclusion_reasons"] = verdict.get(
        "exclusion_reasons") or {}
    for applied_row in applied:
        applied_row["exclusion_reason"] = result[
            "exclusion_reasons"].get(
                str(applied_row.get("eventId")))
    result["board_data"] = board
    if not verdict["ok"]:
        result["booking_allowed"] = False
        result["withheld"] = True
    else:
        # Promotion requires booking_allowed exactly True, so a
        # verified board stamps it explicitly. Judge authority
        # and held mode below can still force it back off.
        result["booking_allowed"] = True
        result["withheld"] = False
    # Judge booking authority is enforced, not merely carried:
    # a proof spin checker forces booking off and withheld on
    # the result and board verification before promotion.
    arbiter_judge.enforce_booking_authority(result, checker)
    # W4 G fresh census: the producer builds the per-final coverage
    # census over hashed artefacts for this one generation, with the
    # five zero-count classes named separately and a second-reader
    # recount. Any named withholding reason turns booking off.
    try:
        result["run_dir"] = run_dir
        result["arbiter_fresh_census"] = fresh_census_from_result(
            result, applied=applied, now=now, early=early)
        _fresh_reasons = result["arbiter_fresh_census"].get(
            "withholding_reasons") or []
        result["arbiter_fresh_census_blocked"] = list(_fresh_reasons)
        if _fresh_reasons:
            result["booking_allowed"] = False
            result["withheld"] = True
    except Exception as exc:  # noqa: BLE001 - fail closed
        result["arbiter_fresh_census"] = {
            "withheld": True,
            "withholding_reasons": [
                "census_build_failed:%s" % type(exc).__name__],
            "rows": [], "counts": {}}
        result["arbiter_fresh_census_blocked"] = list(
            result["arbiter_fresh_census"]["withholding_reasons"])
        result["booking_allowed"] = False
        result["withheld"] = True
    if held:
        # Held stamps last, over every earlier field: no
        # verification pass inside held mode may turn booking
        # on, mint a code, or call the board shippable.
        result.update(held_envelope(result))
    return result, rows, selected



def _headline_divergence(row, final, board_is_selection=True):
    """Named divergence when the written headline differed."""
    rationale = str(row.get("rationale") or "")
    marker = "Analysis pick:"
    if marker not in rationale:
        return None
    written = rationale.split(marker, 1)[1].strip()
    written = written.split(". Confidence")[0].strip().rstrip(".")
    final_text = "%s %s" % (final.get("market"),
                            final.get("outcome"))
    if written.lower().startswith(final_text.lower()):
        return None
    closing = ("The Arbiter final is the headline."
               if board_is_selection else
               "The board verdict stays No bet, so the Arbiter "
               "final is recorded for scoring and is not the "
               "board headline.")
    return ("Written analysis headline differed from the Arbiter "
            "final. Written headline: %s. Arbiter final: %s %s "
            "at odds %.2f. %s"
            % (written, final.get("market"),
               final.get("outcome"),
               float(final["odds"])
               if isinstance(final.get("odds"), (int, float))
               and not isinstance(final.get("odds"), bool)
               else 0.0, closing))


def _stamp_eligibility(row, now, preserve_board_stamp=False):
    """Eligibility stamped in one place, board gates preserved.

    A No bet row is never slip eligible, so its stamp is
    derived false here for every No bet row alike, whatever
    stale, missing or undecided stamp it arrived with and
    whether or not a reason or a final pick stands on it.
    Jordan against Lebanon reached the board verifier on
    30 December 2026 as a No bet row with an undecided stamp
    the verifier rightly refused as unstamped, withholding
    the board. The booking trace still names the No bet
    reason beside the decided false stamp.

    A selection whose board stamp was decided for the exact
    leg that stands keeps that stamp. Every other selection
    is slip eligible under the C-plus rule: gate labels rank
    by penalty and never fence assignment, so the stamp is
    true even when the clean pool fences the leg out of clean
    slips. Reading the clean pool gate into this stamp made
    four labelled selections read ineligible on 24 December
    2026 and failed the eligibility coherence check. The one
    coherent false stamp is a suppressed edge claim with its
    reason named. Clean pool admission stays with the slip
    builder and the board cards. The Arbiter record
    eligibility keeps its own name in the arbiter stamp and
    never overwrites this board stamp.
    """
    if row.get("verdict") != "SELECTION":
        row["slip_eligible"] = False
        if isinstance(row.get("arbiter"), dict):
            row["arbiter"]["slip_eligible"] = False
        return False
    if preserve_board_stamp and isinstance(
            row.get("slip_eligible"), bool):
        if isinstance(row.get("arbiter"), dict):
            row["arbiter"]["slip_eligible"] = row["slip_eligible"]
        return row["slip_eligible"]
    eligible = not (row.get("edge_suppressed")
                    and row.get("edge_suppressed_reason"))
    row["slip_eligible"] = bool(eligible)
    if eligible:
        row["slip_ineligible_reason"] = None
    if isinstance(row.get("arbiter"), dict):
        row["arbiter"]["slip_eligible"] = bool(eligible)
    return bool(eligible)


def _audit_number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") \
        else None


def bound_audit_stamp(event_id, market, specifier, outcome,
                      current_odds, audit, now=None,
                      chosen_card=False):
    """Stamp one evidence audit bound to an exact signed final.

    The stamp names audited event, market, specifier, outcome,
    audited odds, method, source hash and Nigerian time, plus
    the stale reason where stale remains. Stale clears only
    when the audit identity is exact and audited odds equal
    current odds exactly, the tolerance the release gate and
    slip builder already use for audited odds. A fresh price
    alone is never a fresh evidence audit, and a no-bound-audit
    stub is never a real audit verdict.

    Refresh of an existing audit requires its stamp fields:
    audited event, market, specifier, outcome and audited
    odds, carried directly or in the evidence key. Verdict
    and method only is unbound, stays stale by name, and
    audited odds are never synthesised from current odds.
    Chosen-card synthesis is the one exception and only
    behind the explicit chosen_card caller flag, because that
    card judged the chosen leg itself and may carry no audited
    identity fields yet.
    """
    now = now or datetime.now(WAT)
    audit = audit if isinstance(audit, dict) else {}
    verdict = audit.get("verdict") or audit.get("status")
    method = audit.get("method")
    key = audit.get("evidence_key") \
        if isinstance(audit.get("evidence_key"), dict) else {}
    audited = {
        "eventId": audit.get("audited_eventId")
        or key.get("eventId"),
        "market": audit.get("audited_market")
        or key.get("market"),
        "specifier": audit.get("audited_specifier")
        if audit.get("audited_specifier") is not None
        else key.get("specifier"),
        "outcome": audit.get("audited_outcome")
        or key.get("outcome"),
        "odds": _audit_number(
            audit.get("audited_odds")
            if audit.get("audited_odds") is not None
            else key.get("odds")),
    }
    # Identity fields carried must match exactly, chosen card
    # or existing audit alike. Absent fields bind to the final
    # only for a chosen card; on an existing audit they leave
    # the audit unbound, never restamped into a bound one.
    identity_mismatch = (
        (audited["eventId"] not in (None, "")
         and str(audited["eventId"]) != str(event_id))
        or (audited["market"] not in (None, "")
            and str(audited["market"]) != str(market))
        or (audited["specifier"] is not None
            and str(audited["specifier"]) != str(specifier or ""))
        or (audited["outcome"] not in (None, "")
            and str(audited["outcome"]) != str(outcome)))
    stamp_fields_present = (
        audited["eventId"] not in (None, "")
        and audited["market"] not in (None, "")
        and audited["specifier"] is not None
        and audited["outcome"] not in (None, "")
        and audited["odds"] is not None)
    audited_odds = audited["odds"]
    if chosen_card and audited_odds is None:
        audited_odds = _audit_number(
            audit.get("odds") if audit.get("status") else None)
    if chosen_card and audited_odds is None \
            and not identity_mismatch and verdict \
            and method != "no_bound_audit_for_exact_leg":
        # The chosen card judged this exact leg at signing odds.
        audited_odds = _audit_number(current_odds)
    current = _audit_number(current_odds)
    if not verdict:
        stale_reason = "audit_missing"
    elif method == "no_bound_audit_for_exact_leg":
        stale_reason = "no_bound_audit_for_exact_leg"
    elif identity_mismatch:
        stale_reason = "audit_identity_mismatch"
    elif not chosen_card and not stamp_fields_present:
        stale_reason = "unbound_audit_missing_stamp_fields"
        audited_odds = None
    elif audited_odds is None or current is None \
            or audited_odds != current:
        stale_reason = "audited_odds_mismatch_current"
    else:
        stale_reason = None
    source_hash = (audit.get("source_hash")
                   or audit.get("evidence_hash")
                   or audit.get("source_sha256"))
    if not source_hash:
        source = {key: audit.get(key) for key in (
            "verdict", "status", "method", "evidence", "flags",
            "recomputed_prob", "ts") if audit.get(key) is not None}
        source_hash = hashlib.sha256(json.dumps(
            source, sort_keys=True, default=str).encode(
                "utf-8")).hexdigest()
    # The stamp prints the final identity only where the audit
    # is bound to it or a chosen card judged that leg. An
    # unbound or mismatched existing audit keeps the audited
    # identity it actually carried, absent fields absent, so
    # no reader mistakes a synthesised stamp for a bound one.
    bound_identity = stale_reason is None or (
        chosen_card and not identity_mismatch)
    stamp_event = str(event_id) if bound_identity \
        else audited["eventId"]
    stamp_market = market if bound_identity else audited["market"]
    stamp_specifier = (specifier or "") if bound_identity \
        else audited["specifier"]
    stamp_outcome = outcome if bound_identity \
        else audited["outcome"]
    stamp = dict(audit)
    stamp.pop("status", None)
    stamp.update({
        "verdict": verdict,
        "audited_eventId": stamp_event,
        "audited_market": stamp_market,
        "audited_specifier": stamp_specifier,
        "audited_outcome": stamp_outcome,
        "audited_odds": audited_odds,
        "method": method,
        "source_hash": source_hash,
        "audited_at_wat": audit.get("audited_at_wat")
        or audit.get("ts") or now.astimezone(WAT).isoformat(),
        "stale_reason": stale_reason,
        "bound_audit": stale_reason is None,
        "evidence_key": {
            "eventId": stamp_event, "market": stamp_market,
            "specifier": stamp_specifier,
            "outcome": stamp_outcome, "odds": audited_odds},
    })
    return stamp


def _ruling_covers(ruling, event_id, now):
    """True only for a recorded Peter ruling in scope, unexpired.

    A coordinator note, a synthetic stamp outside tests, an
    expired record, or a scope naming neither the stale audit
    nor this event covers nothing. Nobody invents a ruling.
    """
    if not isinstance(ruling, dict):
        return False
    if str(ruling.get("decider") or "").strip() != "Peter Archibong":
        return False
    scope = str(ruling.get("scope") or "").strip()
    if not scope or ("stale" not in scope.lower()
                     and str(event_id) not in scope):
        return False
    expiry_raw = ruling.get("expiry_wat") or ruling.get("expiry")
    try:
        expiry = datetime.fromisoformat(
            str(expiry_raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=WAT)
    return expiry.astimezone(WAT) > now.astimezone(WAT)


def refresh_bound_audits(rows, now=None, ruling=None):
    """Restamp bound audits on signed finals before slip rebuild.

    Runs after exact odds refresh and before final slip
    rebuild, so category search reads audit truth at current
    odds. Returns (rows, report). A stale signed final with
    no covering recorded Peter ruling records its fault by
    name and the report withholds; the slip build re-audit
    may still cure it from evidence, and the verifier hard
    fails any exact final still uncovered after that. A
    covering ruling prints its scope and expiry and keeps
    the stale reason on the stamp. Baish-like rows are never
    forced into a category band to hide stale audit.
    """
    now = now or datetime.now(WAT)
    out = []
    bound, stale, ruled = [], [], []
    for row in rows or []:
        new = copy.deepcopy(row) if isinstance(row, dict) else row
        out.append(new)
        if not isinstance(new, dict) \
                or new.get("verdict") != "SELECTION":
            continue
        arbiter = new.get("arbiter") or {}
        final = arbiter.get("final_pick") \
            if isinstance(arbiter, dict) else None
        if not (new.get("arbiter_final") is True
                or isinstance(final, dict)):
            continue
        identity = final if isinstance(final, dict) else new
        verifier = dict(new.get("goal_verifier") or {})
        audit = verifier.get("evidence_audit") or {}
        stamp = bound_audit_stamp(
            new.get("eventId"), identity.get("market"),
            identity.get("specifier") or "",
            identity.get("outcome"),
            identity.get("odds") if isinstance(final, dict)
            else new.get("odds"),
            audit, now=now)
        verifier["evidence_audit"] = stamp
        new["goal_verifier"] = verifier
        labels = [label for label in (new.get("gate_labels") or [])
                  if label != "evidence_audit_stale"]
        if stamp["stale_reason"] is None:
            new["evidence_audit_stale"] = False
            bound.append(str(new.get("eventId")))
        elif _ruling_covers(ruling, new.get("eventId"), now):
            exception = {
                "decider": "Peter Archibong",
                "scope": str(ruling.get("scope")).strip(),
                "expiry_wat": str(
                    ruling.get("expiry_wat")
                    or ruling.get("expiry")),
                "recorded_at_wat": ruling.get("recorded_at_wat"),
                "stale_reason": stamp["stale_reason"],
            }
            new["audit_ruling_exception"] = exception
            stamp["audit_ruling_exception"] = exception
            new["evidence_audit_stale"] = False
            ruled.append(str(new.get("eventId")))
        else:
            new["evidence_audit_stale"] = True
            labels.append("evidence_audit_stale")
            stale.append({
                "event_id": str(new.get("eventId")),
                "stale_reason": stamp["stale_reason"],
                "audited_odds": stamp["audited_odds"],
                "current_odds": identity.get("odds")
                if isinstance(final, dict) else new.get("odds"),
            })
        new["gate_labels"] = list(dict.fromkeys(labels))
    plain_lines = []
    for item in stale:
        plain_lines.append(
            "Stale audit withholds %s: %s."
            % (item["event_id"], item["stale_reason"]))
    if ruled:
        plain_lines.append(
            "Recorded ruling exception scope: %s. Expiry: %s. "
            "Events: %s." % (
                str(ruling.get("scope")).strip(),
                ruling.get("expiry_wat") or ruling.get("expiry"),
                ", ".join(ruled)))
    report = {
        "bound": bound, "stale": stale, "ruled": ruled,
        "withheld": bool(stale),
        "plain": " ".join(plain_lines),
    }
    return out, report


def _stamp_engine_leg_proof(engine_legs):
    """Atomic lower bound proof on each persisted engine leg.

    Promotion proof stamp, 30 Dec 2026: a stale or replayed
    Arbiter record can carry engine legs with no lb_ev, the
    exact 30 Dec shape, and promotion copying them unchanged
    emptied Best 40 as lb_proof_missing. Each leg stamps
    from its own identity, probability and odds only. The
    other engine leg number is never borrowed, and a leg
    missing probability or odds fails closed with
    lb_proof_fault named on that leg.
    """
    if isinstance(engine_legs, dict):
        for name in ("goat", "oracle"):
            leg = engine_legs.get(name)
            if isinstance(leg, dict):
                leg_parity.stamp_lb_proof(leg)
    return engine_legs


def _restamp_same_leg_claimed(new, final):
    """Bind same leg mirrors to the signed claimed probability.

    Both engines can pick the exact same leg at the exact
    same odds while the Arbiter signs the other engine
    probability. The odds restamp then returns early and
    the board mirrors keep the board engine number beside
    the signed claim: gen1217 replay3 Qilwah, Billericay
    and Braintree failed validator R27 claimed mirror
    mismatch, and the Braintree agreement Best 40 leg
    split from its Oracle record at release. The signed
    claim is the one probability. Mirrors, raw probability,
    edges, expected value and lower bound proof restamp
    from it together, the difference is disclosed as a
    conflict, and edge gate labels restamp from the new
    values. A suppressed edge claim stays suppressed.
    Returns True when mirrors moved.
    """
    stamp = new.get("arbiter") \
        if isinstance(new.get("arbiter"), dict) else {}
    obj = final.get("claimed_probability")
    if not isinstance(obj, dict):
        obj = stamp.get("claimed_probability")
    if not isinstance(obj, dict):
        return False
    identity = {
        "event_id": new.get("eventId") or new.get("event_id"),
        "market": new.get("market"),
        "specifier": new.get("specifier") or "",
        "outcome": new.get("outcome"),
    }
    try:
        status, _reason = \
            claimed_probability.validate_claimed_probability(
                obj, identity,
                final.get("chosen_engine")
                or stamp.get("chosen_engine"))
    except Exception:
        return False
    if status != "present":
        return False
    pct = obj.get("confidence_pct")
    if isinstance(pct, bool) or not isinstance(pct, (int, float)) \
            or not 0.0 < float(pct) < 100.0:
        return False
    pct = float(pct)
    old = new.get("confidence")
    mirrors = [new.get(key) for key in (
        "confidence", "c_hat", "confidence_calibrated",
        "p_win_pct", "raw_prob")]
    if all(isinstance(value, (int, float))
           and not isinstance(value, bool)
           and abs(float(value) - pct) <= 0.051
           for value in mirrors):
        return False
    if isinstance(old, (int, float)) \
            and not isinstance(old, bool):
        new["claimed_probability_conflict"] = \
            claimed_probability.conflict_disclosure(
                pct, float(old))
    for key in ("confidence", "c_hat", "confidence_calibrated",
                "p_win_pct", "raw_prob"):
        new[key] = pct
    if new.get("p_model_pct") is not None:
        new["p_model_pct"] = pct
    # p_win restamps only where it is the selection chance
    # itself. On a plain Double Chance or Draw No Bet leg
    # p_win is the selected side win split beside p_draw:
    # the cover chance is p_win plus p_draw, and the Draw No
    # Bet claim is conditional on no draw. Writing the
    # signed cover or conditional claim into p_win corrupted
    # that split, so the recorded split stands untouched and
    # no p_win is created where the split is absent. Family
    # is inferred from the shipped market first, so a
    # compound Double Chance and Total leg, whose p_win is
    # the compound selection chance, still restamps. A half
    # Double Chance market infers as halves, so the plain
    # market name is judged too, compound names excluded.
    _family = _infer_family(new.get("market"),
                            new.get("outcome")) or str(
        new.get("market_family") or new.get("family")
        or "").strip().lower()
    _market_text = str(new.get("market") or "").strip().lower()
    _split_p_win = _family in ("double_chance", "draw_no_bet") \
        or ("double chance" in _market_text
            and "&" not in _market_text) \
        or "draw no bet" in _market_text
    if not _split_p_win:
        new["p_win"] = pct / 100.0
    new["confidence_source"] = "arbiter_signed_final"
    new["confidence_scale"] = obj.get("scale")
    new["signed_confidence_basis"] = obj.get("basis")
    new["claimed_probability_status"] = "present"
    new["claimed_probability_reason"] = None
    for stale in ("raw_prob_unshrunk", "halves_shrunk_prob",
                  "both_halves_shrunk_prob", "lb_chance",
                  "lb_ev", "lower_bound_ev", "lb_sd",
                  "lb_shrink_weight", "lb_basis",
                  "lb_rank_score", "live_rank_score"):
        new.pop(stale, None)
    if not new.get("edge_suppressed"):
        try:
            import goat_pricing
            triple = new.get("dc_odds") \
                if new.get("market_family") == "double_chance" \
                else None
            new.update(goat_pricing.repair_verdict_pricing(
                new, dc_odds=triple))
        except Exception:
            pass
        try:
            scored = leg_parity.compute_lb(new)
        except Exception:
            scored = {}
        for key, value in (scored or {}).items():
            new[key] = value
        if scored:
            new["lower_bound_ev"] = scored["lb_ev"]
            new["live_rank_score"] = scored.get("lb_rank_score")
    try:
        import board_gate
        board_gate.restamp_edge_gate_labels([new])
    except Exception:
        pass
    return True


def apply_to_verdicts(result, rows, now=None):
    """Apply Arbiter finals to verdict rows as one final record.

    The Arbiter stamp always records the choice between the
    GOAT pick and the Oracle pick, with the record eligibility
    under its own name. The board verdict keeps its own gates.
    A No bet verdict stays No bet with its reason and its
    gate labels as written, its eligibility stamp derived
    not eligible in the one stamping place below, and the
    Arbiter final kept in the stamp for the record and for
    scoring. It never enters the slip pool.

    A selection where the Arbiter chose the board leg itself
    keeps the board fields decided for that exact leg, with
    its odds and odds-derived claim fields restamped from
    the signed final odds when the row price came from
    another priced line. A
    selection where the Arbiter chose a different leg takes
    the final market, outcome, family, thin truth and audit
    stamp, carries the regate label plus every violation
    label the chosen leg proves, and has eligibility
    restamped under the C-plus rule. Either way the
    headline equals the Arbiter final, any written divergence
    is named, and every row carries a booking trace, so the
    report cards, the slip pool and the written headline
    cannot read different boards. Rows with no final pick
    lose any stale Arbiter stamp and still get a named trace.
    """
    now = now or datetime.now(WAT)
    by_id = {f["event_id"]: f for f in result["fixtures"]}
    out = []
    different_leg_ids = set()
    for row in rows:
        new = copy.deepcopy(row)
        fixture = by_id.get(str(row.get("eventId")))
        # Unconditional phantom refusal: a sr:match:11111111
        # row is never signed, priced markets and bindable
        # stamps notwithstanding. It falls through the no
        # final path, which strips any stale Arbiter stamp.
        _phantom = str(row.get("eventId") or "").startswith(
            "sr:match:11111111")
        has_final = bool(fixture and fixture.get("final_pick")
                         and not _phantom)
        preserve_stamp = False
        if has_final:
            _candidate_final = fixture["final_pick"]
            _malformed = None
            if not isinstance(_candidate_final, dict):
                _malformed = "the Arbiter final record is not a record"
            else:
                _missing = [
                    key for key in (
                        "chosen_engine", "market", "specifier",
                        "outcome", "odds", "probability")
                    if key not in _candidate_final]
                if _missing:
                    _malformed = (
                        "the Arbiter final record is missing "
                        "required field(s): "
                        + ", ".join(_missing))
                elif not all(
                        isinstance(_candidate_final.get(key), str)
                        and _candidate_final[key].strip()
                        for key in ("chosen_engine", "market",
                                    "outcome")) or not isinstance(
                        _candidate_final.get("specifier"), str):
                    _malformed = (
                        "the Arbiter final chosen engine, "
                        "market, specifier or outcome is not "
                        "recorded as text")
                elif any(
                        isinstance(_candidate_final.get(key), bool)
                        or not isinstance(
                            _candidate_final.get(key),
                            (int, float))
                        or _candidate_final[key]
                        != _candidate_final[key]
                        or abs(float(_candidate_final[key]))
                        == float("inf")
                        for key in ("odds", "probability")):
                    _malformed = (
                        "the Arbiter final odds or probability "
                        "is not a real number")
                elif _candidate_final.get("claimed_probability") \
                        is not None:
                    _claimed = _candidate_final["claimed_probability"]
                    _status, _reason = (
                        claimed_probability
                        .validate_claimed_probability(
                            _claimed,
                            {"event_id": _candidate_final.get(
                                "event_id"),
                             "market": _candidate_final.get("market"),
                             "specifier": _candidate_final.get(
                                 "specifier"),
                             "outcome": _candidate_final.get(
                                 "outcome")},
                            _candidate_final.get("chosen_engine")))
                    fixture["_claimed_status_recomputed"] = _status
                    fixture["_claimed_reason_recomputed"] = _reason
                    # Audit-only invalid reasons are exactly the
                    # named calibration reasons: market source and
                    # unknown basis. Every other invalid reason
                    # fails closed, including basis evidence, board
                    # date, generation, signed time, source field,
                    # push, snapshot, artefact, engine, specifier,
                    # identity, schema, and hash faults.
                    if _status == "invalid" and _reason not in (
                            "probability_source_not_engine_claim",
                            "claimed_probability_basis_unknown"):
                        _malformed = (
                            "the Arbiter final claimed probability "
                            "is invalid: " + str(_reason))
            if _malformed:
                # Fail closed by name. The board row stands
                # as written, no final is applied, no cover
                # stamp can verify, and the reason travels
                # on the row for the gate records.
                new["arbiter_final"] = False
                new.pop("double_chance_cover", None)
                new["double_chance_cover_refused_reason"] = \
                    _malformed
                has_final = False
        if has_final:
            final = fixture["final_pick"]
            # Promotion stamps proof before any slip build
            # reads these verdicts: the signed final and both
            # engine legs carry the atomic triple from their
            # own exact leg, even when the record arrived
            # stale with no lb_ev, as on 30 Dec 2026.
            leg_parity.stamp_lb_proof(final)
            _stamp_engine_leg_proof(fixture.get("engine_legs"))
            record = fixture["record"]
            chosen_card = (fixture["goat_card"]
                           if final["chosen_engine"] == "goat"
                           else fixture["oracle_card"])
            is_selection = row.get("verdict") == "SELECTION"
            divergence = _headline_divergence(
                new, final, board_is_selection=is_selection)
            # The Arbiter stamp always records the fact check
            # and the choice between the GOAT pick and the
            # Oracle pick. The record eligibility keeps its
            # own name so it can never be read as board slip
            # eligibility.
            _safe = arbiter_core.sanitise_judge_labels(record)
            # Cohort comes from the shared coherent validator on
            # the original record, never from the label
            # sanitiser alone, so a conflicting identity field
            # dropped by the stamp cannot manufacture a judge
            # decision or purchase proof.
            _safe["decision_cohort"] = \
                arbiter_core.coherent_judge_cohort(record)
            _agreement = arbiter_core.agreement_fact(record)
            new["arbiter"] = {
                "mode": "live",
                "chosen_engine": final["chosen_engine"],
                "path": record.get("path"),
                "reason": record.get("reason"),
                "agreement": _agreement,
                "agreement_case": _agreement,
                "strong_agreement":
                    record.get("strong_agreement") is True,
                "goat_pick": fixture["goat_card"].get("leg"),
                "oracle_pick": fixture["oracle_card"].get("leg"),
                # Best 40 slice 1: full engine legs persist
                # beside the identity picks, which stay as they
                # are for existing readers. An older fixture
                # record without engine legs stamps None, never
                # a rebuilt guess.
                "engine_legs": copy.deepcopy(
                    fixture.get("engine_legs")),
                "goat_decision": fixture["goat_card"].get("decision"),
                "oracle_decision":
                    fixture["oracle_card"].get("decision"),
                "oracle_no_bet_reason":
                    fixture["oracle_card"].get("no_bet_reason"),
                "oracle_engine_version": (
                    fixture["oracle_card"].get("core") or {}).get(
                        "engine_version"),
                "judge_route": _safe["judge_route"],
                "judge_route_attempted":
                    _safe["judge_route_attempted"],
                "judge_provider": _safe["judge_provider"],
                "judge_model": _safe["judge_model"],
                "intended_judge_model":
                    _safe["intended_judge_model"],
                "decision_cohort": _safe["decision_cohort"],
                "judge_degraded": _safe["judge_degraded"],
                "judge_triggers": _safe["judge_triggers"],
                "judge_margin": record.get("margin"),
                "judge_error_kind": _safe["judge_error_kind"],
                "judge_latency_ms": record.get("judge_latency_ms"),
                "judge_attempts": record.get("judge_attempts"),
                "judge_transport_attempts": record.get(
                    "judge_transport_attempts"),
                "judge_verdict_engine": record.get(
                    "judge_verdict_engine"),
                "deterministic_winner_engine": record.get(
                    "deterministic_winner_engine"),
                "judge_overrode_deterministic":
                    _safe["judge_overrode_deterministic"],
                "agreement_audit_due": _safe["agreement_audit_due"],
                "judge_fallback_cause":
                    _safe["judge_fallback_cause"],
                "model_fact_check_ran":
                    _safe["model_fact_check_ran"],
                "judge_model_attempted":
                    _safe["judge_model_attempted"],
                "judge_model_response_received":
                    _safe["judge_model_response_received"],
                "judge_model_decided":
                    _safe["judge_model_decided"],
                **_fact_check_note_stamp(record, _safe),
                "agreement_audit_seed":
                    _agreement_audit_seed_stamp(record),
                "presentation": fixture.get("presentation"),
                "record_slip_eligible": bool(
                    record.get("slip_eligible")),
                "gate_failures": record.get("gate_failures"),
                "odds_retrieved_at": final.get("odds_retrieved_at"),
                "odds_snapshot_id": final.get("odds_snapshot_id"),
                "odds_source": final.get("odds_source"),
                "final_pick": dict(
                    final,
                    claimed_probability=copy.deepcopy(
                        final.get("claimed_probability")),
                    claimed_probability_status=fixture.get(
                        "_claimed_status_recomputed",
                        "missing" if final.get(
                            "claimed_probability") is None
                        else "invalid"),
                    claimed_probability_reason=fixture.get(
                        "_claimed_reason_recomputed",
                        final.get("claimed_probability_reason")
                        if final.get("claimed_probability") is None
                        else "claimed_probability_not_recomputed")),
                "claimed_probability": copy.deepcopy(
                    final.get("claimed_probability")),
                "claimed_probability_status": fixture.get(
                    "_claimed_status_recomputed",
                    "missing" if final.get("claimed_probability")
                    is None else "invalid"),
                "claimed_probability_reason": fixture.get(
                    "_claimed_reason_recomputed",
                    final.get("claimed_probability_reason")
                    if final.get("claimed_probability") is None
                    else "claimed_probability_not_recomputed"),
            }
            for _attempt_field in (
                    "judge_latency_ms", "judge_attempts",
                    "judge_transport_attempts"):
                if new["arbiter"][_attempt_field] is None:
                    del new["arbiter"][_attempt_field]
            new["arbiter_agreement"] = bool(final.get("agreement"))
            _headline_odds = final.get("odds")
            _headline_odds = (
                float(_headline_odds)
                if isinstance(_headline_odds, (int, float))
                and not isinstance(_headline_odds, bool)
                and _headline_odds == _headline_odds
                and abs(float(_headline_odds)) != float("inf")
                else 0.0)
            headline = ("Arbiter final: %s%s %s at odds %.2f. "
                        "Chosen engine: %s."
                        % (final.get("market"),
                           " (%s)" % final["specifier"]
                           if final.get("specifier") else "",
                           final.get("outcome"), _headline_odds,
                           final.get("chosen_engine")))
            if is_selection:
                same_leg = (
                    str(row.get("market") or "")
                    == str(final["market"])
                    and str(row.get("specifier") or "")
                    == str(final["specifier"] or "")
                    and str(row.get("outcome") or "")
                    == str(final["outcome"]))
                preserve_stamp = same_leg
                if same_leg:
                    # The Arbiter chose the board selection
                    # itself. The thin data flag, the gate
                    # labels and the slip eligibility were
                    # decided for this exact leg and must
                    # never be recomputed from the Arbiter
                    # card, whose coverage and audit fields
                    # answer a different question. The odds
                    # are the signed final odds, though: a
                    # row priced from another priced line at
                    # 2.88 beside the signed final at 2.94
                    # shipped the Lottery leg at the wrong
                    # price on 30 December 2026 (St Johnstone
                    # against Hearts) and the verifier
                    # withheld the board. Restamp the odds
                    # and every odds-derived claim field from
                    # the signed final in the one shared
                    # definition, never from a priced line,
                    # then restamp the edge gate labels the
                    # repriced values prove. At the signed
                    # odds already, the row stands unchanged.
                    try:
                        _restamped = leg_parity.\
                            restamp_signed_final_claims(
                                new, final,
                                fair_probability=(
                                    chosen_card.get("core")
                                    or {}).get(
                                        "fair_probability"))
                    except Exception:
                        _restamped = False
                    if _restamped:
                        try:
                            import board_gate
                            board_gate.\
                                restamp_edge_gate_labels([new])
                        except Exception:
                            pass
                    # Same leg, signed claim may still name
                    # the other engine probability at the
                    # same odds. Bind mirrors to it, and
                    # reconcile the family stamp to the
                    # market identity: four gen1217 replay3
                    # Double Chance and Total finals kept
                    # double_chance on this path and R33
                    # judged a compound outcome as a plain
                    # cover. Family is a function of the
                    # shipped market, never a leftover stamp.
                    _restamp_same_leg_claimed(new, final)
                    try:
                        import board_gate
                        board_gate.reconcile_reasons(new)
                    except Exception:
                        pass
                    if not isinstance(new.get("thin_data"), bool):
                        new["thin_data"] = bool(
                            final.get("thin_data"))
                    if not new.get("data_tier"):
                        new["data_tier"] = (
                            "thin" if new.get("thin_data")
                            else "full")
                    if not isinstance(new.get("lb_ev"),
                                      (int, float)) \
                            and not new.get("edge_suppressed") \
                            and isinstance(
                                final.get("lower_bound_ev"),
                                (int, float)):
                        # Same exact leg, so the whole atomic
                        # triple fills together, both
                        # spellings with basis and push
                        # snapshot, never the value alone.
                        new["lb_ev"] = final["lower_bound_ev"]
                        new["lower_bound_ev"] = \
                            final["lower_bound_ev"]
                        new["lb_basis"] = final.get("lb_basis")
                        new["p_push"] = final.get("p_push")
                        new["p_push_pct"] = final.get(
                            "p_push_pct")
                else:
                    different_leg_ids.add(str(row.get("eventId")))
                    new["market"] = final["market"]
                    new["specifier"] = final["specifier"]
                    new["outcome"] = final["outcome"]
                    new["odds"] = final["odds"]
                    # Family is inferred from the chosen market
                    # by the one merge inference. The final
                    # stamp can carry a story code guess from
                    # an older record, and a guessed
                    # asian_handicap family priced a push split
                    # that does not exist while hiding Double
                    # Chance pricing on 24 December 2026. A
                    # market with no canonical family keeps a
                    # plain None stamp, never a guess.
                    family = _infer_family(final["market"],
                                           final["outcome"])
                    if family is None and final.get(
                            "chosen_engine") != "oracle":
                        family = final.get("market_family")
                    new["market_family"] = family
                    new["family"] = family
                    # Restamp every derived claim field from
                    # the chosen leg. Keeping the board leg
                    # c_hat, raw probability and edge fields
                    # beside Oracle odds quarantined 45 of 46
                    # Oracle picks as edge inconsistent on
                    # 23 Dec 2026 and collapsed clean coverage.
                    # Oracle stays exactly imported. The
                    # Arbiter still chooses only. This joining
                    # stamp only makes the chosen leg coherent.
                    core = chosen_card.get("core") or {}
                    _prob = final.get("probability")
                    probability = (
                        float(_prob) * 100
                        if isinstance(_prob, (int, float))
                        and not isinstance(_prob, bool)
                        and 0 < float(_prob) < 1 else 0.0)
                    _odds = final.get("odds")
                    odds = (
                        float(_odds)
                        if isinstance(_odds, (int, float))
                        and not isinstance(_odds, bool)
                        and float(_odds) > 1 else 1.0)
                    fair = core.get("fair_probability")
                    # A fair stamp normalised across overlapping
                    # outcomes is not this leg implied chance.
                    # Goal Bounds 1-5+ at odds 1.05 carried a
                    # 9.6 percent fair stamp on 24 December
                    # 2026 and made an 82.9 point raw edge. A
                    # de-vigged fair chance sits near the raw
                    # implied chance, never a tenth of it.
                    # Outside that band the plain implied
                    # chance prices the leg, the same fallback
                    # a missing fair stamp already took.
                    implied = 100.0 / odds
                    if isinstance(fair, (int, float)) \
                            and not isinstance(fair, bool) \
                            and 0 < float(fair) < 1 \
                            and 0.5 * implied <= float(fair) * 100 \
                            <= 1.02 * implied:
                        implied = float(fair) * 100
                    raw = core.get("raw_probability")
                    raw_probability = (
                        float(raw) * 100
                        if isinstance(raw, (int, float))
                        and 0 < float(raw) < 1 else probability)
                    new["confidence"] = probability
                    new["c_hat"] = probability
                    new["confidence_calibrated"] = probability
                    new["raw_prob"] = raw_probability
                    new["p_model_pct"] = probability
                    new["implied_prob"] = implied
                    new["p_fair_live"] = implied / 100.0
                    new["value_edge"] = probability - implied
                    new["raw_edge"] = raw_probability - implied
                    new["claimed_raw_edge_pts"] = new["raw_edge"]
                    new["edge_live_pts"] = new["raw_edge"]
                    if isinstance(final.get("slip_score"),
                                  (int, float)):
                        new["slip_score"] = final["slip_score"]
                        new["combined_score"] = final["slip_score"]
                    age_s = core.get("odds_age_s")
                    if isinstance(age_s, (int, float)):
                        new["odds_age_hours"] = float(age_s) / 3600
                    # Push, split and ranking fields decided
                    # for the board leg must not judge the
                    # chosen leg. Clearing them and stopping
                    # there shipped a missing push split, a
                    # stale printed expected value, a stale
                    # live edge and no lower bound chance on
                    # 24 December 2026. Every cleared stamp is
                    # restamped below from the chosen leg or
                    # named unknown so pricing suppresses.
                    for stale in (
                            "recomputed_prob", "lb_chance",
                            "lb_ev", "lb_sd", "lb_shrink_weight",
                            "lb_basis", "lb_rank_score",
                            "live_rank_score", "ranking_edge",
                            "bound_market", "bound_outcome",
                            "bound_odds", "dc_odds", "dc_basis",
                            "p_win_dc",
                            # Lane 1820, 26 Dec 2026: the board
                            # leg unshrunk claim judged the other
                            # leg. Keeping it let coherence
                            # normalise resurrect the GOAT 64.2
                            # beside Oracle Multiscores odds
                            # 4.57 on Ramtha, and the 47.6 point
                            # gap quarantined the signed final
                            # in every category, 26 of 27 exact.
                            "raw_prob_unshrunk",
                            "halves_shrunk_prob",
                            "both_halves_shrunk_prob"):
                        new.pop(stale, None)
                    market_text = str(final["market"]).lower()
                    outcome_text = str(final["outcome"]).lower()
                    push_capable = family in (
                        "draw_no_bet", "asian_handicap",
                        "handicap", "asian_totals")
                    half_line = ".5" in outcome_text or \
                        ".5" in str(final["specifier"] or "")
                    if family == "double_chance":
                        # No push on a cover. The structured
                        # split and the actual triple come from
                        # the card stamp or the evaluated cover
                        # record on this row. Without a triple
                        # the canonical repair suppresses the
                        # edge claim by name below.
                        new["p_push_pct"] = 0.0
                        new["p_push"] = 0.0
                        new["push_split_known"] = True
                        new["push_split_source"] = \
                            "double_chance_no_push"
                        cover = _dc_cover_record(row)
                        triple = core.get("dc_odds") or \
                            cover.get("triple")
                        side = {"home or draw": "home",
                                "1x": "home",
                                "draw or away": "away",
                                "x2": "away",
                                "home or away": "home",
                                "12": "home"}.get(outcome_text)
                        if "home" in cover and side:
                            new["p_win"] = cover[side]
                            new["p_draw"] = cover["draw"]
                        elif isinstance(row.get("p_win"),
                                        (int, float)) \
                                and isinstance(row.get("p_draw"),
                                               (int, float)) \
                                and side and side in str(
                                    row.get("outcome") or "").lower():
                            # The board leg named this same side
                            # with its structured split recorded,
                            # so the split describes this fixture
                            # side and draw, not the old market.
                            new["p_win"] = row["p_win"]
                            new["p_draw"] = row["p_draw"]
                        else:
                            new.pop("p_win", None)
                            new.pop("p_draw", None)
                    elif push_capable and not half_line:
                        # A whole line can push and no source
                        # record here proves the split. Name it
                        # unknown so pricing suppresses the
                        # claim instead of inventing a value.
                        new.pop("p_push_pct", None)
                        new.pop("p_push", None)
                        new.pop("p_win", None)
                        new.pop("p_draw", None)
                        new["push_split_known"] = False
                        new["push_split_source"] = \
                            "promotion_no_push_record"
                    else:
                        new["p_push_pct"] = 0.0
                        new["p_push"] = 0.0
                        new["push_split_known"] = True
                        new["push_split_source"] = \
                            "chosen_leg_no_push_outcome"
                        new["p_win"] = probability / 100.0
                        new.pop("p_draw", None)
                    new["p_lose"] = max(
                        0.0, 1.0 - probability / 100.0
                        - float(new.get("p_push_pct") or 0.0)
                        / 100.0)
                    # One canonical pricing repair recomputes
                    # printed and stored expected value, value
                    # edge, raw edge and live edge on the push
                    # aware basis, and prices Double Chance
                    # from the actual triple margin removed.
                    try:
                        import goat_pricing
                        repaired = goat_pricing.\
                            repair_verdict_pricing(
                                new,
                                dc_odds=triple
                                if family == "double_chance"
                                else None)
                        new.update(repaired)
                    except Exception:
                        # Never ship the board leg printed value
                        # beside the chosen leg. Recompute the
                        # plain push aware value here.
                        push_pct = float(
                            new.get("p_push_pct") or 0.0)
                        ev = probability * odds + push_pct - 100.0
                        new["ev_value"] = round(ev, 4)
                        new["ev_printed_pts"] = round(ev, 1)
                        new["negative_ev"] = bool(ev < 0)
                        new["p_win_pct"] = probability
                        new["p_push_pct"] = push_pct
                        new["p_lose_pct"] = round(
                            100.0 - probability - push_pct, 4)
                    new["p_conditional_win_pct"] = probability
                    # Lower bound proof recomputed by the one
                    # lower bound definition on this row, whose
                    # probability and odds now name the chosen
                    # leg. Stamping a value beside a cleared
                    # lb_chance failed slip proof on twenty
                    # one shipped legs.
                    try:
                        scored = leg_parity.compute_lb(new)
                    except Exception:
                        scored = {}
                    for key, value in scored.items():
                        new[key] = value
                    if scored:
                        # Both spellings, one stamp, with the
                        # push snapshot already on the row.
                        new["lower_bound_ev"] = scored["lb_ev"]
                        new["live_rank_score"] = scored.get(
                            "lb_rank_score")
                    new["thin_data"] = bool(final.get("thin_data"))
                    new["data_tier"] = final.get("data_tier") or (
                        "thin" if final.get("thin_data") else "full")
                    # The Arbiter chose a different exact leg
                    # than the board selection. The old
                    # eligibility stamp judged the other leg,
                    # so it is cleared and restamped below
                    # under the C-plus rule. A stale true or
                    # false from the other leg must never
                    # carry across.
                    new["slip_eligible"] = None
                    if not new.get("edge_suppressed"):
                        new["slip_ineligible_reason"] = None
                    # Gate labels judged the board leg: story
                    # alignment, value, audit and thin labels
                    # for that leg must not judge a different
                    # chosen leg. Carrying them held the
                    # 23 Dec 2026 headline pool at 2 while 19
                    # finals passed every fence that judged
                    # their own leg. Clearing them and stopping
                    # there shipped twenty unlabelled legs on
                    # 24 December 2026. The regate tag stands
                    # here and the missing label stamp after
                    # the loop recomputes every violation on
                    # the chosen leg into gate_labels, story
                    # truth included, so no fence is weakened
                    # and no label is invented.
                    new["gate_labels"] = [
                        "arbiter_chosen_leg_regate"]
                    new["ranking_penalty_pts"] = 25.0
                    if isinstance(new.get("combined_score"),
                                  (int, float)):
                        new["combined_score_labelled"] = round(
                            new["combined_score"] - 25.0, 2)
                        new["ranking_edge"] = \
                            new["combined_score_labelled"]
                    # Family reason text must name the shipped
                    # leg. The board leg reason named the old
                    # market on four fixtures and failed as a
                    # structural defect. Reconcile by the one
                    # board gate mechanism. A leg with no
                    # canonical family clears the old selected
                    # flag first, or reconcile stamps the board
                    # leg family onto the chosen leg.
                    if family is None:
                        fams = new.get("evaluated_families")
                        if isinstance(fams, dict):
                            for rec in fams.values():
                                if isinstance(rec, dict):
                                    rec["selected"] = False
                    try:
                        import board_gate
                        board_gate.reconcile_reasons(new)
                    except Exception:
                        pass
                # bookAs is the booking identity early leg
                # building reads. Restamp it to the Arbiter final
                # so a different chosen leg can never ship the
                # pre-Arbiter market at Arbiter odds. The market
                # identifier is the exact identifier bound from
                # the frozen bucket for this final leg, carried
                # through to the top level and the booking
                # identity together. The old writer nulled the
                # booking identity identifier whenever the chosen
                # market differed from the board market and never
                # restamped the top level, so Baku SC v Cabrayil
                # shipped Double Chance with no identifier and
                # five swap log finals carried a stale board
                # identifier beside an empty booking identity on
                # 24 Dec 2026. A board identifier is kept only
                # when it already names this exact leg, market,
                # specifier and outcome together. It is never
                # guessed from another market.
                old_book_as = new.get("bookAs") or {}
                bound_id = str(final.get("market_id") or "") or None
                if bound_id is None and (
                        old_book_as.get("market_name")
                        == final["market"]
                        and str(old_book_as.get("specifier") or "")
                        == str(final["specifier"] or "")
                        and old_book_as.get("selection_desc")
                        == final["outcome"]):
                    bound_id = (str(old_book_as.get("market_id") or "")
                                or None)
                if bound_id is None and same_leg:
                    bound_id = str(new.get("market_id") or "") or None
                new["market_id"] = bound_id
                new["bookAs"] = {
                    "market_name": final["market"],
                    "specifier": final["specifier"] or "",
                    "selection_desc": final["outcome"],
                    "market_id": bound_id,
                }
                # Fail closed only on a named binding fault from
                # the frozen bucket. A legacy final with no
                # identifier data at all keeps the board gate
                # decision, and the board validator still fences
                # a shipped identity with no identifier.
                new["booking_identity_fault"] = (
                    None if bound_id
                    else final.get("booking_identity_fault"))
                _clear_stale_devig(new)
                audit_card = ((chosen_card.get("core") or {})
                              .get("audit") or {})
                existing_audit = ((new.get("goal_verifier") or {})
                                  .get("evidence_audit") or {})
                # Bound audit stamp, commit 5 finality: audit
                # provenance names exact event, market,
                # specifier, outcome, audited odds, method,
                # source hash and Nigerian time. Stale clears
                # only on exact identity at current odds. A
                # no-bound-audit UNVERIFIABLE stub stays stale
                # by name awaiting fresh audit, never a real
                # audit verdict. No audit at all leaves the
                # row stale truth as written for the repair
                # stage, with the reason stamped where stale
                # already stands.
                if audit_card.get("status") or existing_audit:
                    merged_audit = dict(existing_audit)
                    if audit_card.get("status"):
                        # The chosen card audit judged the final
                        # leg. An existing stamp naming the old
                        # board leg must not poison it; identity
                        # fields the card itself carries still
                        # bind exactly in the stamp helper.
                        for key in ("audited_eventId",
                                    "audited_market",
                                    "audited_specifier",
                                    "audited_outcome",
                                    "audited_odds",
                                    "evidence_key"):
                            if audit_card.get(key) is None:
                                merged_audit.pop(key, None)
                            else:
                                merged_audit[key] = \
                                    audit_card[key]
                        merged_audit["status"] = \
                            audit_card.get("status")
                        merged_audit["method"] = \
                            audit_card.get("method")
                        for key in ("source_hash", "evidence",
                                    "flags", "recomputed_prob",
                                    "ts", "audited_odds"):
                            if audit_card.get(key) is not None:
                                merged_audit[key] = \
                                    audit_card[key]
                    stamp = bound_audit_stamp(
                        row.get("eventId"), final["market"],
                        final["specifier"] or "",
                        final["outcome"], final["odds"],
                        merged_audit, now=now,
                        chosen_card=bool(
                            audit_card.get("status")))
                    verifier = dict(
                        new.get("goal_verifier") or {})
                    verifier["evidence_audit"] = stamp
                    new["goal_verifier"] = verifier
                    new["evidence_audit_stale"] = \
                        stamp["stale_reason"] is not None
                new["headline_market"] = final["market"]
                new["headline_specifier"] = final["specifier"]
                new["headline_outcome"] = final["outcome"]
                new["headline_divergence"] = divergence
                if divergence:
                    headline += " " + divergence
                old_rationale = str(
                    new.get("rationale") or "").strip()
                new["rationale"] = (
                    headline + " " + old_rationale).strip()
                new["no_bet_reason"] = None
                new["no_bet_reason_code"] = None
            else:
                # A No bet verdict keeps its verdict, its
                # empty market fields, its reason and its gate
                # labels as written; its slip eligibility is
                # derived not eligible in the one stamping
                # place below. Only the Arbiter stamp above, the
                # recorded final headline fields naming the
                # board row itself, and thin fields the board
                # left blank are added, for the record and
                # for scoring. A story pick behind a No bet
                # gate is never promoted into a selection.
                if not isinstance(new.get("thin_data"), bool):
                    new["thin_data"] = bool(final.get("thin_data"))
                if not new.get("data_tier"):
                    new["data_tier"] = (
                        "thin" if new.get("thin_data") else "full")
                new["headline_market"] = row.get("market")
                new["headline_specifier"] = row.get("specifier")
                new["headline_outcome"] = row.get("outcome")
                new["headline_divergence"] = divergence
                recorded = (
                    "Arbiter final recorded: %s%s %s at odds "
                    "%.2f. Chosen engine: %s. The board verdict "
                    "stays No bet, so this final is kept for "
                    "the record and for scoring and it does "
                    "not enter the slip pool."
                    % (final.get("market"),
                       " (%s)" % final["specifier"]
                       if final.get("specifier") else "",
                       final.get("outcome"),
                       float(final["odds"])
                       if isinstance(final.get("odds"),
                                     (int, float))
                       and not isinstance(final.get("odds"), bool)
                       else 0.0,
                       final.get("chosen_engine")))
                if divergence:
                    recorded += " " + divergence
                old_rationale = str(
                    new.get("rationale") or "").strip()
                new["rationale"] = (
                    recorded + " " + old_rationale).strip()
        else:
            # A stale Arbiter stamp from an earlier board must
            # not make a started or No bet row read as a final.
            new.pop("arbiter", None)
            new.pop("arbiter_agreement", None)
            new.pop("booking_identity_fault", None)
            preserve_stamp = new.get("verdict") == "SELECTION"
        # The data tier follows the thin stamp in one place,
        # for final rows and kicked off rows alike. A stale
        # thin tier beside a false thin stamp and a published
        # score of fifty five failed the board verifier on
        # 24 December 2026, because promotion filled the tier
        # only when blank and the kicked off row had no
        # Arbiter final. The thin stamp itself is not changed
        # here; the verifier judges it against the published
        # score. The restamp needs a score or story basis on
        # the row. With no basis at all the recorded tier is
        # the only evidence left, so it stands as recorded
        # and the verifier names any mismatch instead of the
        # producer erasing the evidence first.
        thin_basis = (
            isinstance(new.get("story_thin_data"), bool)
            or any(isinstance(new.get(key), (int, float))
                   and not isinstance(new.get(key), bool)
                   for key in ("data_score_published",
                               "story_data_score",
                               "story_data_100", "data_100",
                               "verdict_data_score",
                               "data_score")))
        if thin_basis and isinstance(new.get("thin_data"), bool):
            new["data_tier"] = (
                "thin" if new["thin_data"] else "full")
        # Lane 110 bound combined cover stamp. An exact full
        # match Double Chance Arbiter final chosen from the
        # Oracle pick can carry no win and draw split, because
        # the Oracle evidence holds only the combined cover
        # chance. The stamp binds that chance to this fixture,
        # the exact market, specifier and outcome, the odds
        # snapshot that priced the final, the final odds and
        # the source the final itself names. No source is
        # invented here: a final with no real named source
        # clears the stamp with a named reason and the
        # validator fails closed. The
        # missing split limitation prints in full words on the
        # rationale, and the queued producer repair to record
        # the split is named. Every other row loses any stale
        # stamp and any stale missing split sentence, so a
        # stamp or sentence from an earlier leg or board can
        # never verify or describe a different selection. The
        # validator fails closed when any binding is missing,
        # including a missing odds snapshot identity.
        missing_split_note = (
            "The win and draw split is missing for this "
            "Double Chance selection. Only the combined "
            "cover chance is recorded, and the producer "
            "repair to record the split is queued.")
        # Lane 113: explicit final status on the row itself.
        # The validator never infers it from a copied record.
        new["arbiter_final"] = bool(
            has_final and new.get("verdict") == "SELECTION")
        new.pop("double_chance_cover", None)
        _early_refusal = new.pop(
            "double_chance_cover_refused_reason", None)

        def _numeric(value):
            if isinstance(value, bool) or value is None:
                return None
            try:
                return float(value)
            except (TypeError, ValueError):
                return None

        def _real_number(value):
            # A probability or price must be a real number in
            # the record, never a boolean, a numeric string, or
            # a non-finite value dressed as evidence.
            if isinstance(value, bool) or not isinstance(
                    value, (int, float)):
                return None
            number = float(value)
            if number != number or number in (
                    float("inf"), float("-inf")):
                return None
            return number

        _split_present = [
            field for field in ("p_win", "p_draw")
            if _numeric(new.get(field)) is not None]
        _final = final if has_final and isinstance(
            final, dict) else {}
        _exact_dc = has_final and str(
            _final.get("market") or "").strip().lower() == \
            "double chance"
        _candidate = bool(
            has_final and new.get("verdict") == "SELECTION"
            and _final.get("chosen_engine") == "oracle"
            and _exact_dc and len(_split_present) < 2)
        _refusal = None
        _final_probability = _real_number(
            _final.get("probability"))
        _final_odds = _real_number(_final.get("odds"))
        _source = _final.get("odds_source")
        _source = _source.strip() if isinstance(
            _source, str) else ""
        _snapshot = _final.get("odds_snapshot_id")
        _snapshot = _snapshot.strip() if isinstance(
            _snapshot, str) else ""
        if _candidate:
            # Lane 113: a malformed final pick clears the
            # stamp with a named reason. It never crashes the
            # board run and never stamps partial evidence.
            if _final_probability is None or not (
                    0 < _final_probability < 1):
                _refusal = (
                    "the Arbiter final probability is not a "
                    "real number strictly between zero and one")
            elif "specifier" not in _final or not isinstance(
                    _final.get("specifier"), str):
                _refusal = (
                    "the Arbiter final specifier is missing or "
                    "not recorded as text")
            elif not isinstance(_final.get("outcome"), str) \
                    or _final["outcome"] not in (
                        "Home or Draw", "Draw or Away",
                        "Home or Away", "1X", "X2", "12",
                        "1 or X", "X or 2", "1 or 2"):
                _refusal = (
                    "the Arbiter final outcome is missing, "
                    "not recorded as text, or not a lawful "
                    "full match Double Chance outcome")
            elif not isinstance(_final.get("market"), str) \
                    or not _final["market"].strip():
                _refusal = (
                    "the Arbiter final market is missing or "
                    "not recorded as text")
            elif str(_final.get("event_id") or "") != str(
                    new.get("eventId") or "") \
                    or not new.get("eventId"):
                _refusal = (
                    "the Arbiter final is not bound to this "
                    "fixture")
            elif _final_odds is None or _final_odds <= 1:
                _refusal = (
                    "the Arbiter final odds are not a real "
                    "number above 1.00")
            elif not _snapshot:
                _refusal = (
                    "the odds snapshot identity that priced "
                    "the Arbiter final is missing")
            elif _source.lower() in (
                    "", "oracle_pick", "oracle pick", "oracle",
                    "generic", "unknown", "none",
                    "no odds recorded", "unpriced"):
                _refusal = (
                    "the Arbiter final source is missing or "
                    "only a generic placeholder, so no real "
                    "source binds the cover stamp")
        if _candidate and _refusal is None:
            # One lawful same leg shape carries a lone win
            # field with a driver meaning and no draw field.
            # That lone field is not a split. It is cleared
            # and named on the stamp, never silently read as
            # half a split, and the claimed chance aligns to
            # the chosen final whose headline the row carries.
            _cleared = None
            if len(_split_present) == 1:
                _cleared = _split_present[0]
                new.pop(_cleared, None)
            _cover_pct = round(_final_probability * 100.0, 4)
            _claim_aligned = False
            for _claim in ("c_hat", "confidence"):
                _claimed = _numeric(new.get(_claim))
                if _claimed is not None and abs(
                        _claimed - _cover_pct) > 0.6:
                    new[_claim] = _cover_pct
                    _claim_aligned = True
            if _claim_aligned:
                # The board edge claim was priced from the old
                # claimed chance and no actual Double Chance
                # triple prices the aligned claim, so the edge
                # claim is suppressed by name instead of
                # shipping stale. The pricing check then keeps
                # the row out of slips honestly.
                for _field in ("ev_value", "ev_printed_pts",
                               "raw_edge", "value_edge",
                               "edge_live_pts"):
                    new[_field] = None
                new["edge_suppressed"] = True
                new["edge_suppressed_reason"] = \
                    "dc_no_actual_triple"
            _generation = ""
            for _home in (
                    new.get("generation_id"),
                    (new.get("arbiter") or {}).get(
                        "generation_id")
                    if isinstance(new.get("arbiter"), dict)
                    else None,
                    _final.get("generation_id")):
                if isinstance(_home, str) and _home.strip():
                    _generation = _home.strip()
                    break
            if _generation:
                new["generation_id"] = _generation
            _stamp = {
                "event_id": str(new.get("eventId") or ""),
                "market": _final["market"],
                "specifier": _final["specifier"],
                "outcome": _final["outcome"],
                "chosen_engine": "oracle",
                "source": _source,
                "snapshot_id": _snapshot,
                # Lane 113: snapshot binding is the interim
                # limit while no board generation identity
                # exists on merged main, and the stamp names
                # it as such. A row carrying a generation
                # identity binds that exact identity beside
                # the snapshot instead.
                "binding": (
                    "board_generation_and_snapshot"
                    if _generation else
                    "snapshot_interim_no_generation_identity"),
                "cover_pct": _cover_pct,
                "odds": _final_odds,
                "split_status": "missing",
                "lone_split_field_cleared": _cleared,
                "missing_split_note": missing_split_note,
                "producer_split_repair": "queued",
            }
            if _generation:
                _stamp["generation_id"] = _generation
            new["double_chance_cover"] = _stamp
            rationale = str(new.get("rationale") or "").strip()
            if missing_split_note not in rationale:
                new["rationale"] = (
                    rationale + " " + missing_split_note).strip()
        else:
            if _candidate and _refusal:
                new["double_chance_cover_refused_reason"] = \
                    _refusal
            elif _early_refusal:
                new["double_chance_cover_refused_reason"] = \
                    _early_refusal
            rationale = str(new.get("rationale") or "")
            if missing_split_note in rationale:
                new["rationale"] = rationale.replace(
                    missing_split_note, "").strip()
        eligible = _stamp_eligibility(
            new, now, preserve_board_stamp=preserve_stamp)
        if new.get("booking_identity_fault"):
            # A leg whose identity truly cannot bind exactly
            # fails closed by name. It stays a recorded final
            # for scoring and never reaches slips as bookable.
            eligible = False
            new["slip_eligible"] = False
            new["slip_ineligible_reason"] = (
                new["booking_identity_fault"])
            if isinstance(new.get("arbiter"), dict):
                new["arbiter"]["slip_eligible"] = False
        kickoff = _kickoff(new)
        # The trace names clean pool consideration, which is
        # a narrower fence than the C-plus eligibility stamp.
        # A labelled leg can be eligible and still watchlist
        # for clean slips, and the trace must say so plainly.
        clean_pool = eligible
        if new.get("verdict") == "SELECTION":
            try:
                import board_presentation
                clean_pool = bool(
                    board_presentation.gate_pass(new, now))
            except Exception:
                clean_pool = eligible
        if new.get("verdict") != "SELECTION":
            trace = {"state": "no_bet",
                     "reason": new.get("no_bet_reason_code")
                     or "no_bet"}
        elif kickoff is not None and kickoff <= now:
            trace = {"state": "started_not_bookable",
                     "reason": "kicked_off"}
        elif clean_pool:
            trace = {"state": "in_slip_pool",
                     "reason": "clean pool consideration; booked "
                               "state is named on the slip trace"}
        elif new.get("booking_identity_fault"):
            trace = {"state": "watchlist",
                     "reason": new["booking_identity_fault"]}
        else:
            trace = {"state": "watchlist",
                     "reason": "hard gate named on the board card"}
        new["booking_trace"] = trace
        out.append(new)
    # Stamp every violation the shipped leg actually carries
    # into gate_labels, story truth included. The board gate
    # stamp is the one lawful mechanism: it only adds missing
    # labels, refreshes the ranking penalty, and leaves a
    # clean selection byte for byte unchanged. Promotion
    # never called it, so a different chosen leg shipped with
    # one regate tag beside twenty unlabelled violations and
    # a story flag judging the old board leg on 24 December
    # 2026. The stamp runs on different leg rows and on rows
    # carrying verifier stamps, whose audit labels the merge
    # time gate could not have known. An ordinary same leg
    # row with no verifier stamp keeps its board labels
    # exactly as written.
    try:
        import board_gate
        board_gate.stamp_missing_gate_labels([
            row for row in out
            if str(row.get("eventId")) in different_leg_ids
            or isinstance(row.get("goal_verifier"), dict)
            or row.get("verifier_label")])
    except Exception:
        pass
    for row in out:
        if str(row.get("eventId")) not in different_leg_ids:
            continue
        labels = row.get("gate_labels") or []
        row["decision_reason"] = (
            "Assigned %s %s @ %s; confidence %.1f%% (true win), "
            "value edge %+.1f pts, EV %+.1f pts; labels: %s"
            % (row.get("market"), row.get("outcome"),
               row.get("odds"),
               float(row.get("confidence") or 0.0),
               float(row.get("value_edge") or 0.0),
               float(row.get("ev_value") or 0.0),
               ", ".join(str(label) for label in labels)
               or "none"))
    out.sort(key=lambda r: (0 if (_kickoff(r) or now) > now else 1,
                            _kickoff(r) or now))
    return out



def _repository_leg_projection(leg, finals_by_id=None):
    """One repository slip leg, exact odds bound to signed row.

    Lane616 commit 6: candidate construction, duplicate
    removal, parity stamp, leg object, and this repository
    projection bind odds, implied probability, edge fields,
    odds age, retrieved time, snapshot identity, and audit
    audited odds from the same refreshed signed final record
    whenever the leg identity equals an exact signed final.
    Alternative leg proof and lawful labels ride along, as
    before, so the verifier projection cannot disagree with
    the canonical slips document. The signed final odds bind
    beside the row: an exact row priced from another priced
    line at 2.88 projects at the signed final odds 2.94 with
    its claim fields restamped in the one shared definition,
    never at the stale row price (St Johnstone against
    Hearts, 30 December 2026).
    """
    leg = leg if isinstance(leg, dict) else {}
    final = (finals_by_id or {}).get(str(leg.get("eventId") or ""))
    exact = bool(
        isinstance(final, dict)
        and str(final.get("market") or "").strip()
        == str(leg.get("market") or "").strip()
        and str(final.get("specifier") or "").strip()
        == str(leg.get("specifier") or "").strip()
        and str(final.get("outcome") or "").strip()
        == str(leg.get("outcome") or "").strip())
    source = copy.deepcopy(final) if exact else leg
    restamped = False
    if exact:
        try:
            signed = leg_parity.signed_final_pick(source)
            if signed is not None:
                restamped = leg_parity.\
                    restamp_signed_final_claims(source, signed)
        except Exception:
            restamped = False
    audit = ((source.get("goal_verifier") or {})
             .get("evidence_audit") or {})
    return {
        "event_id": str(leg.get("eventId") or leg.get("event_id")),
        "eventId": str(leg.get("eventId") or leg.get("event_id")),
        "market": leg.get("market"),
        "market_id": leg.get("market_id") or source.get("market_id"),
        "market_family": leg.get("market_family") or source.get("market_family"),
        "raw_prob": source.get("raw_prob", leg.get("raw_prob")),
        "bookAs": copy.deepcopy(leg.get("bookAs") or source.get("bookAs")),
        "specifier": leg.get("specifier") or "",
        "outcome": leg.get("outcome"),
        "odds": source.get("odds"),
        "implied_prob": source.get("implied_prob"),
        "value_edge": source.get("value_edge"),
        "raw_edge": source.get("raw_edge"),
        "ev_value": source.get("ev_value"),
        "odds_age_hours": source.get("odds_age_hours"),
        "odds_retrieved_at": source.get("odds_retrieved_at"),
        "odds_snapshot_id": source.get("odds_snapshot_id"),
        "audited_odds": (
            audit.get("audited_odds")
            if isinstance(audit, dict) else None),
        "odds_binding": copy.deepcopy(
            ({"source": "arbiter_signed_final",
              "odds": source.get("odds"),
              "implied_prob": source.get("implied_prob"),
              "odds_snapshot_id":
                  source.get("odds_snapshot_id")}
             if restamped else leg.get("odds_binding")) or (
                {"source": "refreshed_signed_verdict_row",
                 "odds": source.get("odds"),
                 "odds_snapshot_id":
                     source.get("odds_snapshot_id")}
                if exact else None)),
        "home": source.get("home") or leg.get("home"),
        "away": source.get("away") or leg.get("away"),
        "c_hat": source.get("c_hat"),
        "confidence_calibrated": source.get("confidence_calibrated"),
        "lb_ev": source.get("lb_ev"),
        "lb_chance": source.get("lb_chance"),
        "lb_basis": source.get("lb_basis"),
        "below_clean_floor": source.get(
            "below_clean_floor", leg.get("below_clean_floor")),
        "odds_check": copy.deepcopy(
            source.get("odds_check") if _odds_check_coherent(
                source, leg) else None),
        "thin_data": bool(leg.get("thin_data")),
        "confidence": (source.get("confidence")
                       if restamped
                       else leg.get("confidence")),
        "is_alt": leg.get("is_alt"),
        "alt_reason": leg.get("alt_reason"),
        "board_pick": leg.get("board_pick"),
        "slip_leg": leg.get("slip_leg"),
        "sourced_from": leg.get("sourced_from"),
        "speculative_labels": leg.get("speculative_labels"),
        "lottery_booking_safety_only": leg.get(
            "lottery_booking_safety_only"),
        # The builder exact identity stamp rides the
        # projection, as it rides the canonical slips
        # document. Dropping it left every seated Lottery
        # leg unproven to the board verifier and census
        # gate sole exact count, so lawful capacity
        # exceptions blocked promotion, replay2 2 Jan 2027.
        "exact_final_identity": copy.deepcopy(
            leg.get("exact_final_identity")),
    }



def _odds_check_coherent(source, leg):
    """True only when odds_check proof agrees with the signed row.

    Snapshot identity, market, outcome and book odds must match,
    and checked_at must parse and sit within the ten minute
    snapshot window of the retrieval time it names. A stale or
    unreadable checked_at drops the whole odds_check so the
    validator withholds by name instead of trusting old proof.
    """
    check = source.get("odds_check")
    if not isinstance(check, dict):
        return False
    if not check.get("snapshot_id") or check.get(
            "snapshot_id") != source.get("odds_snapshot_id"):
        return False
    if check.get("market") != leg.get("market") or check.get(
            "outcome") != leg.get("outcome") or check.get(
            "book_odds") != source.get("odds"):
        return False
    def _moment(raw):
        try:
            moment = datetime.fromisoformat(
                str(raw).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
        return moment if moment.tzinfo else moment.replace(
            tzinfo=timezone.utc)
    checked = _moment(check.get("checked_at"))
    retrieved = _moment(source.get("odds_retrieved_at"))
    if checked is None or retrieved is None:
        return False
    return abs((checked - retrieved).total_seconds()) <= 600

def stamp_board_provenance(rows, now=None, early=False):
    """Stamp early, odds age, snapshot and phantom proof in place.

    Purpose: the 1 Jan 2027 early board withheld because finals
    carried no early_pass_done (Overnight pool empty), a swapped
    pick lost odds_age_hours, no selection carried an odds
    snapshot identity or checked-at time, and a bindable
    placeholder fixture carries a bindable stamp. Inputs are
    applied verdict rows and the build time. Snapshot identity
    is stamped only when every selection was retrieved in one
    acquisition sweep within ten minutes and none needs a
    refresh; the identity names that sweep by its earliest
    retrieval, never a fabricated fresh price. Failure leaves
    rows unstamped so the validator withholds by name.
    """
    rows = [r for r in rows or [] if isinstance(r, dict)]
    if early:
        for row in rows:
            if row.get("verdict") == "SELECTION":
                row["early_pass_done"] = True
    now_dt = now if isinstance(now, datetime) else datetime.now(
        timezone.utc)
    retrieved = []
    for row in rows:
        if row.get("verdict") != "SELECTION":
            continue
        _a = row.get("arbiter") if isinstance(
            row.get("arbiter"), dict) else {}
        _f = _a.get("final_pick") if isinstance(
            _a.get("final_pick"), dict) else {}
        raw = _f.get("odds_retrieved_at") or row.get(
            "odds_retrieved_at")
        try:
            moment = datetime.fromisoformat(
                str(raw).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            if raw:
                row.pop("odds_age_hours", None)
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        retrieved.append(moment)
        base = now_dt if now_dt.tzinfo else now_dt.replace(
            tzinfo=timezone.utc)
        if moment <= base:
            row["odds_age_hours"] = round(
                (base - moment).total_seconds() / 3600.0, 2)
        else:
            row.pop("odds_age_hours", None)
    selections = [r for r in rows if r.get("verdict") == "SELECTION"]
    _now_utc = None
    if now_dt is not None:
        _now_utc = now_dt if now_dt.tzinfo else now_dt.replace(
            tzinfo=timezone.utc)
    def _d(v):
        return v if isinstance(v, dict) else {}
    def _surfaces(r):
        """Every holder carrying snapshot identity on one row.

        One list drives collection, stamping and clearing, so a
        surface can never be read but not stamped, or stamped
        but not cleared on refusal. The third element says
        whether an absent key is created on stamp; nested
        acquisition records are only rewritten when they
        already carry an identity. Variant spellings are
        listed too, so a forged label cannot survive beside
        the derived identity.
        """
        def _h(v):
            return v if isinstance(v, dict) else None
        _arb = _h(r.get("arbiter"))
        _fin = _h((_arb or {}).get("final_pick"))
        _rfin = _h(r.get("final_pick"))
        _rafin = _h(r.get("arbiter_final_pick"))
        _event = _h(r.get("event"))
        _out = [
            (r, "odds_snapshot_id", True),
            (r, "snapshot_id", False),
            (_arb, "odds_snapshot_id", True),
            (_arb, "snapshot_id", False),
            (_fin, "odds_snapshot_id", True),
            (_fin, "snapshot_id", False),
            (_rfin, "odds_snapshot_id", False),
            (_rfin, "snapshot_id", False),
            (_rafin, "odds_snapshot_id", False),
            (_rafin, "snapshot_id", False),
            (_event, "odds_snapshot_id", False),
            (_event, "snapshot_id", False),
            (_h(r.get("double_chance_cover")), "snapshot_id",
             True),
            (_h(r.get("double_chance_cover")),
             "odds_snapshot_id", False),
            (_h(r.get("dc_cover_stamp")), "snapshot_id", False),
            (_h(r.get("dc_cover_stamp")),
             "odds_snapshot_id", False),
            (_h(r.get("odds_check")), "snapshot_id", False),
            (_h(r.get("odds_check")), "odds_snapshot_id",
             False),
            (_h((_arb or {}).get("odds_check")), "snapshot_id",
             False),
            (_h((_arb or {}).get("odds_check")),
             "odds_snapshot_id", False),
            (_h((_fin or {}).get("odds_check")), "snapshot_id",
             False),
            (_h((_fin or {}).get("odds_check")),
             "odds_snapshot_id", False),
            (_h((_rfin or {}).get("odds_check")), "snapshot_id",
             False),
            (_h((_rfin or {}).get("odds_check")),
             "odds_snapshot_id", False),
            (_h((_rafin or {}).get("odds_check")), "snapshot_id",
             False),
            (_h((_rafin or {}).get("odds_check")),
             "odds_snapshot_id", False),
            (_h((_event or {}).get("odds_check")),
             "snapshot_id", False),
            (_h((_event or {}).get("odds_check")),
             "odds_snapshot_id", False),
            (_h(r.get("arbiter_odds_refresh")), "snapshot_id",
             False),
            (_h(r.get("arbiter_odds_refresh")),
             "odds_snapshot_id", False),
            (_h((_arb or {}).get("arbiter_odds_refresh")),
             "snapshot_id", True),
            (_h((_arb or {}).get("arbiter_odds_refresh")),
             "odds_snapshot_id", False),
            (_h(r.get("odds_binding")), "odds_snapshot_id",
             False),
            (_h(r.get("odds_binding")), "snapshot_id", False),
        ]
        # A valid signed claimed probability is never a
        # snapshot surface. Its snapshot identity was hashed
        # at signing, so stamping the acquisition identity
        # into it, or clearing it on provenance refusal,
        # broke the hash on every signed selection in
        # gen1217 replay2 and R27 read
        # claimed_probability_invalid board wide. The valid
        # claim stands byte identical and its signing time
        # bucket identity never counts as a second board
        # snapshot. Valid means valid for this row: the
        # claim is judged against the row identity and the
        # chosen engine the row records, never against
        # itself, so a claim signed for another leg or
        # another engine earns no exemption. Holders that
        # name different chosen engines, or none, prove no
        # chosen engine and earn no exemption either. An
        # unsigned or invalid claimed holder is not signed
        # proof, so its variant labels still join collection,
        # stamping and clearing like every other surface and
        # a forged label cannot survive.
        _identity = {
            "event_id": r.get("eventId") or r.get("event_id"),
            "market": r.get("market"),
            "specifier": r.get("specifier") or "",
            "outcome": r.get("outcome"),
        }
        _engines = {
            str(_holder.get("chosen_engine")).strip()
            for _holder in (r, _arb, _fin, _rfin, _rafin)
            if isinstance(_holder, dict)
            and isinstance(_holder.get("chosen_engine"), str)
            and _holder.get("chosen_engine").strip()}
        _chosen_engine = next(iter(_engines)) \
            if len(_engines) == 1 else None
        for _holder in (r, _arb, _fin, _rfin, _rafin):
            _claimed = _h((_holder or {}).get(
                "claimed_probability"))
            if _claimed is None:
                continue
            try:
                _status, _reason = (
                    claimed_probability
                    .validate_claimed_probability(
                        _claimed, _identity, _chosen_engine))
            except Exception:
                _status = "invalid"
            if _status == "present":
                continue
            _out.append((_claimed, "odds_snapshot_id", False))
            _out.append((_claimed, "snapshot_id", False))
        return [(h, k, create) for h, k, create in _out
                if h is not None]
    _existing = set()
    for r in selections:
        for _holder, _key, _create in _surfaces(r):
            _v = _holder.get(_key)
            if _v:
                _existing.add(_v if isinstance(_v, str)
                              else "__malformed__")
    if selections and len(retrieved) == len(selections) \
            and not any(r.get("needs_odds_refresh")
                        for r in selections) \
            and len(_existing) <= 1 \
            and "__malformed__" not in _existing \
            and (max(retrieved) - min(retrieved)).total_seconds() <= 600 \
            and max(retrieved) <= _now_utc \
            and (_now_utc - min(retrieved)).total_seconds() \
                <= 4 * 3600:
        # Never trust a pre-existing identity: it is not bound
        # to the retrieval sweep it claims to name, so a forged
        # or stale label would gain fresh proof. The identity
        # is always derived from the earliest retrieval in the
        # one sweep; a single differing label is discarded,
        # mixed labels refuse above.
        snapshot_id = (
            "acquisition:" + min(retrieved).astimezone(
                timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        for row in selections:
            _sa = _d(row.get("arbiter"))
            _sf = _d(_sa.get("final_pick"))
            row["odds_check"] = {
                "checked_at": (
                    _sf.get("odds_retrieved_at")
                    or row.get("odds_retrieved_at")),
                "snapshot_id": snapshot_id,
                "market": row.get("market"),
                "outcome": row.get("outcome"),
                "book_odds": row.get("odds")}
            for _holder, _key, _create in _surfaces(row):
                if _create or _key in _holder:
                    _holder[_key] = snapshot_id
    elif selections:
        for row in selections:
            for _holder, _key, _create in _surfaces(row):
                _holder.pop(_key, None)
    try:
        import board_presentation as _bp
    except ImportError:
        _bp = None
    for row in rows:
        if not str(row.get("eventId") or "").startswith(
                "sr:match:11111111"):
            continue
        # Unconditional refusal stamp: any forged or priced
        # bind proof is rewritten to False. The count stays
        # factual only when a nested event names this exact
        # fixture; a nested event naming another fixture, or
        # none, mints no count for the row.
        for _k in ("placeholder_id",
                   "placeholder_bindable_markets",
                   "placeholder_markets_bind"):
            row.pop(_k, None)
            if isinstance(row.get("event"), dict):
                row["event"].pop(_k, None)
        if _bp is not None:
            _bp.stamp_placeholder(row)
        else:
            row["placeholder_id"] = True
            row["placeholder_bindable_markets"] = 0
            row["placeholder_markets_bind"] = False
        if isinstance(row.get("event"), dict):
            _ids = [row["event"].get(k) for k in
                    ("eventId", "event_id", "id")]
            if any(v and str(v) != str(row.get("eventId"))
                   for v in _ids) or str(
                    row["event"].get("eventId") or "") != str(
                    row.get("eventId")):
                row["placeholder_bindable_markets"] = 0
            elif _bp is not None:
                probe = dict(row["event"])
                probe["eventId"] = row.get("eventId")
                for _k in ("placeholder_id",
                           "placeholder_bindable_markets",
                           "placeholder_markets_bind"):
                    probe.pop(_k, None)
                _bp.stamp_placeholder(probe)
                row["placeholder_bindable_markets"] = max(
                    row.get("placeholder_bindable_markets") or 0,
                    probe.get("placeholder_bindable_markets")
                    or 0)
            row["event"]["placeholder_id"] = True
            row["event"]["placeholder_markets_bind"] = False
        row["placeholder_markets_bind"] = False
    return rows



def _native_projection(result, applied, events, now):
    """Oracle native 25 projected entries for this board.

    Inputs: producer result, applied verdict rows, run folder
    events and the build time. Output: (projected entries,
    status text). The imported Oracle native route runs
    verbatim over the same frozen bucket the Arbiter read,
    events plus verdicts through build_bucket, then
    oracle_native_chosen.produce and build_artefact. The
    artefact rides the result so the producer writes
    oracle_native_categories.json for the booking caller
    under the promoted generation. Failure claims nothing:
    no events, or a producer fault, returns no entries and
    a named status, so emit rows stay named exceptions and
    exact coverage withholds honestly instead of dressing
    a held mapped population as native.
    """
    if not events:
        return [], ("native_events_absent: events not supplied "
                    "at slip build; native rows emit as named "
                    "exceptions")
    try:
        import arbiter_producers
        import oracle_native_chosen
        import oracle_native_slips
        # One kicked off data void fixture with no usable raw
        # markets killed the whole native population on 2 Jan
        # 2027, because this projection fed every run folder
        # event to build_bucket while the main Arbiter path
        # filters first. Skip and name unusable fixtures, the
        # same plumbing the main path applies, so usable
        # fixtures still produce native rows.
        usable_events, skipped = \
            arbiter_producers.usable_bucket_events(events)
        packet = arbiter_producers.build_bucket(
            usable_events, applied, now.isoformat())
        population = oracle_native_chosen.produce(
            packet["fixtures"], now.timestamp())
        artefact = oracle_native_chosen.build_artefact(
            population,
            generation_id=(result or {}).get("generation_id"))
        if skipped:
            artefact["native_skipped_fixtures"] = skipped
    except Exception as exc:  # noqa: BLE001 - named, no claim
        return [], ("native_producer_failed: %s; native rows "
                    "emit as named exceptions and claim no "
                    "coverage" % type(exc).__name__)
    if isinstance(result, dict):
        result["oracle_native_artefact"] = artefact
    projected = oracle_native_slips.project_native_entries(
        artefact.get("categories") or [])
    status = (
        "native_categories_built: %d native rows from the "
        "imported Oracle chosen population" % len(projected))
    if skipped:
        status += (
            "; skipped %d fixture(s) with no usable raw "
            "markets, named: %s" % (
                len(skipped),
                ", ".join(row["event_id"]
                          for row in skipped[:10])))
    return projected, status


def repository_slips(result, applied, now, run_dir=None,
                     document=None, early=False, board_type=None,
                     held=False):
    """Fill slips through the repository slip builder only.

    The pool is the Arbiter final picks and nothing else. Each final
    pick row carries the Arbiter stamp, the thin data flag, and the
    chosen engine audit verdict, so the repository builder applies
    the approved slip rules, fences thin and unsupported legs, ships
    short slips short, and never pads. There is no run folder sort
    and no hand built category fill in this path. A builder failure
    is named and fails closed with empty categories.
    """
    finals = [copy.deepcopy(row) for row in applied
              if isinstance(row.get("arbiter"), dict)
              and row.get("verdict") == "SELECTION"]
    # Promotion into the slip pool stamps engine legs onto
    # the verdicts before the slip build, 30 Dec 2026. The
    # Best 40 pool reads engine legs only from the verdict
    # Arbiter stamp, so a row reaching here without them
    # built slips with the pool absent while the Arbiter
    # record held the legs. Stamp the exact fixture legs
    # from the result, with atomic lower bound proof from
    # each leg alone, before the builder runs. A fixture
    # with no engine legs in the result stamps nothing and
    # the builder names the absent pool, never a guess.
    _fixtures_by_id = {
        str(fixture.get("event_id")): fixture
        for fixture in (result or {}).get("fixtures") or []
        if isinstance(fixture, dict)}
    for row in finals:
        stamp = row.get("arbiter") or {}
        if not isinstance(stamp.get("engine_legs"), dict):
            fixture = _fixtures_by_id.get(
                str(row.get("eventId") or row.get("event_id")))
            if fixture is not None and isinstance(
                    fixture.get("engine_legs"), dict):
                stamp["engine_legs"] = copy.deepcopy(
                    fixture["engine_legs"])
        _stamp_engine_leg_proof(stamp.get("engine_legs"))
        if isinstance(stamp.get("final_pick"), dict):
            leg_parity.stamp_lb_proof(stamp["final_pick"])
        row["arbiter"] = stamp
    try:
        import slip_builder
        cfg = slip_builder.load_config()
        events = enrichment = None
        if run_dir:
            names = run_names(early)
            for candidates, target in ((names["events"], "events"),
                                       (names["enrichment"],
                                        "enrichment")):
                path = _first_existing(run_dir, candidates)
                if path:
                    with open(path, encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    if target == "events":
                        events = loaded
                    else:
                        enrichment = loaded
        declared_board_type = board_type or (
            "early" if early else "main")
        built = slip_builder.build_slips(
            finals, cfg=cfg, regen_time=now, events=events,
            enrichment=enrichment, run_dir=run_dir,
            board_type=declared_board_type)
        # Oracle native 25 build in the producer, 2 Jan 2027,
        # so emit rows claim, sit lawful empty or stand as
        # named exceptions from the real native population,
        # and exact coverage counts native claims beside the
        # GOAT categories. Before this the native artefact
        # was built only in the report phase, after the
        # promotion decision, and every native row emitted
        # native_not_wired.
        native_entries, native_status = _native_projection(
            result, applied, events, now)
        emit63_doc = slip_builder.emit63_board(
            slip_builder._featured12_safe(finals, now), built,
            board_date=str(now)[:10],
            native_slips=native_entries or None)
        if document is not None:
            # The canonical slips.json document, in the shape the
            # report writer ships, so promotion and report rebuild
            # can never disagree about which pool filled the slips.
            import tomorrow_close
            doc = slip_builder.slips_document(
                built, slip_builder.display_map(cfg))
            tomorrow_close.stamp_slips(doc["slips"])
            # Exactly 63 ordered rows ride the canonical slips
            # document, so the board that goes out carries every
            # slip as built, with lawful empty and named
            # exception rows printed, never missing.
            doc["emit63"] = emit63_doc
            doc["native_categories"] = native_entries
            doc["native_status"] = native_status
            _artefact = (result or {}).get(
                "oracle_native_artefact")
            if isinstance(_artefact, dict):
                import oracle_native_slips as _native_slips
                doc["native_artefact_sha256"] = \
                    _native_slips.native_artefact_hash(
                        _artefact.get("categories"))
            document.update(doc)
    except Exception as exc:
        failed = {"source": "repository_slip_builder",
                  "pool": "arbiter_final_picks_only",
                  "status": "failed_closed",
                  "failure": "%s: %s" % (type(exc).__name__, exc),
                  "categories": {}}
        if held:
            failed.update({"held": True, "codes": [],
                           "code_count": 0,
                           "booking_allowed": False,
                           "withheld": True})
        return failed
    finals_by_id = {str(row.get("eventId") or ""): row
                    for row in finals}
    categories = {}
    for name, info in built.items():
        legs = [_repository_leg_projection(leg, finals_by_id)
                for leg in info.get("legs") or []]
        categories[name] = {
            "legs": legs,
            "empty_reason": info.get("empty_reason"),
            "tier1_pool_proof": info.get("tier1_pool_proof"),
            "notes": info.get("notes"),
        }
        # Identical-set alias marks must survive projection:
        # the verifier judges actual code claims from these
        # categories, and an alias dropped here reads as a
        # second identical code claim under another name.
        for field in ("alias_of", "canonical_category",
                      "alias_categories", "alias_disclosure",
                      "code_claim", "shared_identical_leg_set",
                      "duplicate_of"):
            if info.get(field) is not None:
                categories[name][field] = info.get(field)
        if info.get("aliased_legs"):
            categories[name]["aliased_legs"] = [
                {"leg": _repository_leg_projection(
                    row.get("leg") or {}, finals_by_id),
                 "alias_of": row.get("alias_of"),
                 "canonical_category": row.get(
                     "canonical_category"),
                 "code_claim": row.get("code_claim"),
                 "alias_disclosure": row.get(
                     "alias_disclosure")}
                for row in info.get("aliased_legs") or []
                if isinstance(row, dict)]
    built_record = {"source": "repository_slip_builder",
                    "pool": "arbiter_final_picks_only",
                    "status": "built",
                    "final_picks_in_pool": len(finals),
                    "categories": categories,
                    # Same 63 rows as the canonical document, so
                    # slips_arbiter.json never shows 26 alone.
                    "emit63": copy.deepcopy(emit63_doc),
                    # Native rows beside, never inside, the
                    # GOAT categories: native slips book
                    # through their own caller and journal, so
                    # counting them here for exact coverage
                    # cannot mint a code twice.
                    "native_categories": native_entries,
                    "native_status": native_status}
    if held:
        # Builder entry needs no held flag: build_slips
        # writes nothing and mints nothing, so held stamps
        # ride the producer envelope around it.
        built_record.update({"held": True, "codes": [],
                             "code_count": 0,
                             "booking_allowed": False,
                             "withheld": True})
    return built_record


def _build_parser():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--all-fixtures", action="store_true")
    parser.add_argument(
        "--board-type", choices=("main", "remaining-fixtures",
                                  "early"), default=None,
        help="declare the board type before slips are built; "
             "remaining-fixtures is never inferred after empties")
    # Judge configuration is accepted as strings on purpose. The
    # checker factory names misconfiguration and the Arbiter uses
    # degraded deterministic fallback. Argument parsing must never
    # crash the board for a lowercase thinking level, an invalid
    # route, or an invalid timeout forwarded by a caller.
    parser.add_argument(
        "--judge-route", default=None,
        help="judge route; Gemini is testing until launch and Kimi "
             "through Token Pass Plus is the intended launch route")
    parser.add_argument(
        "--judge-gemini-connector", default=None,
        help="registered connector name for Gemini testing; this is "
             "configuration, never a credential value")
    parser.add_argument(
        "--judge-gemini-fallback-connector", default=None,
        help="second registered connector name for Gemini "
             "testing, used only on credential, quota, "
             "provider, network or timeout faults; "
             "configuration, never a credential value")
    parser.add_argument("--judge-gemini-model", default=None)
    parser.add_argument(
        "--judge-gemini-thinking-level", default=None)
    parser.add_argument(
        "--judge-claude-connector", default=None,
        help="registered connector name for the Claude route; "
             "configuration, never a credential value")
    parser.add_argument("--judge-claude-model", default=None)
    parser.add_argument(
        "--judge-gateway-connector", default=None,
        help="registered connector name for the Vercel gateway "
             "route; configuration, never a credential value")
    parser.add_argument("--judge-gateway-model", default=None)
    parser.add_argument("--judge-timeout-seconds", default=None)
    parser.add_argument(
        "--held", action="store_true",
        help="held proof only: build in memory with no judge "
             "checker, print the held envelope, and write no "
             "canonical file, journal, receipt, or code")
    parser.add_argument(
        "--early", action="store_true",
        help="promote the early pass files (early_verdicts.json "
             "and early_slips.json) instead of the main pair")
    return parser


def _judge_environ_from_args(args, environ=None):
    """Judge environment writes in lane500 exact pair order.

    Route, Gemini connector, Gemini model, Gemini thinking
    level, Claude connector, Claude model, gateway connector,
    gateway model, timeout. The same order as the parser flags
    and both forwarding callers, so the four places read as one
    checklist. Values are configuration names only, never a
    credential value.
    """
    judge_environ = dict(environ or {})
    # Lane 747: never forward an inherited dark-slot flag to
    # the checker. The producer main passes the full process
    # environment here, so without this strip a stray parent
    # value, padded or exact, would arm a dark Claude or
    # Vercel route beside the forwarded route, connector, and
    # model names. The fence in arbiter_judge is unchanged:
    # arming still works only when the flag is deliberately
    # placed in the immediate checker environment, the explicit
    # test harness path, never by inheritance through here.
    judge_environ.pop("GOAT_JUDGE_DARK_SLOT", None)
    pairs = (
        ("judge_route", "GOAT_JUDGE_ROUTE"),
        ("judge_gemini_connector", "GOAT_JUDGE_GEMINI_CONNECTOR"),
        ("judge_gemini_fallback_connector",
         "GOAT_JUDGE_GEMINI_FALLBACK_CONNECTOR"),
        ("judge_gemini_model", "GOAT_JUDGE_GEMINI_MODEL"),
        ("judge_gemini_thinking_level",
         "GOAT_JUDGE_GEMINI_THINKING_LEVEL"),
        ("judge_claude_connector", "GOAT_JUDGE_CLAUDE_CONNECTOR"),
        ("judge_claude_model", "GOAT_JUDGE_CLAUDE_MODEL"),
        ("judge_gateway_connector",
         "GOAT_JUDGE_GATEWAY_CONNECTOR"),
        ("judge_gateway_model", "GOAT_JUDGE_GATEWAY_MODEL"),
        ("judge_timeout_seconds", "GOAT_JUDGE_TIMEOUT_S"),
    )
    for attr, env_name in pairs:
        value = getattr(args, attr, None)
        if attr == "judge_timeout_seconds":
            if value is not None:
                judge_environ[env_name] = str(value)
        elif value:
            judge_environ[env_name] = value
    return judge_environ


def _alias_disagreement(row):
    """Named fault when eventId and event_id both present and differ."""
    if not isinstance(row, dict):
        return None
    first = row.get("eventId")
    second = row.get("event_id")
    if isinstance(first, str) and first.strip() \
            and isinstance(second, str) and second.strip() \
            and first.strip() != second.strip():
        return "event_identity_disagreement:%s,%s" % (
            first.strip(), second.strip())
    return None


def _artefact_hash(value):
    """sha256 of canonical JSON for one named artefact."""
    encoded = json.dumps(value, sort_keys=True,
                         separators=(",", ":"),
                         default=str).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _early_carryover_row(row, fixture_ids, early_generation):
    """True only for the one lawful early carryover row.

    Inputs: applied verdict row, main fixture event ids, and
    the early pass generation from its manifest. Output:
    bool. The early pass fixture is appended as-is into the
    main envelope by merge_main, carrying the early
    generation as provenance. That row is not a main fixture
    and its stamp proves early promotion only, the same
    reading _source_envelope already applies. Anything else,
    a wrong early generation, an early flagged main fixture,
    or a stale row with no early flag, returns False and
    still mismatches by name at the census gate.
    """
    if not isinstance(row, dict) \
            or row.get("early_pass_done") is not True:
        return False
    if not isinstance(early_generation, str) \
            or not early_generation.strip():
        return False
    if row.get("generation_id") != early_generation.strip():
        return False
    event_id = str(row.get("eventId")
                   or row.get("event_id") or "").strip()
    return bool(event_id) and event_id not in fixture_ids


def fresh_census_from_result(result, applied=None, now=None,
                             artefact_hashes=None, early=False):
    """Build the fresh Arbiter coverage census from production rows.

    Inputs: producer result dict, applied verdict rows (read from
    result when omitted), optional epoch, optional artefact hash map.
    Outputs: arbiter_census_recount census document with per-final
    exact identity rows derived from the signed finals and the
    slips artefact, five zero-count classes, separate named
    artefact hashes, booleans and second-reader recount.
    Kicked-off buffer exclusions and No bet decisions are named
    with their event identities and skipped rather than counted
    as uncovered faults. Duplicate applied rows, duplicate
    finals and eventId/event_id disagreement fault by name.
    Failures: never raises; malformed inputs become named
    withholding reasons.
    """
    import arbiter_census_recount as acr
    result = result if isinstance(result, dict) else {}
    if applied is None:
        applied = (result.get("applied") or result.get("verdicts")
                   or result.get("applied_verdicts") or [])
    applied = applied if isinstance(applied, (list, tuple)) else []
    # The applied verdicts travel in the persisted record so
    # the gate can hash bind the verdicts artefact and prove
    # No bet skips from a source outside the census itself.
    result["applied_verdicts"] = list(applied)
    identity_reasons = []
    applied_counts = {}
    applied_by_id = {}
    for row in applied:
        if not isinstance(row, dict):
            continue
        disagreement = _alias_disagreement(row)
        if disagreement and disagreement not in identity_reasons:
            identity_reasons.append(disagreement)
        event_id = str(row.get("eventId")
                       or row.get("event_id") or "").strip()
        if not event_id:
            continue
        applied_counts[event_id] = applied_counts.get(event_id, 0) + 1
        # First row stands for reading; the duplicate itself
        # faults by name below, never last-row-wins silently.
        applied_by_id.setdefault(event_id, row)
    for event_id, count in sorted(applied_counts.items()):
        if count > 1:
            identity_reasons.append(
                "duplicate_applied_row:%sx%s" % (event_id, count))
    population = ((result.get("reconciliation") or {})
                  .get("category_population") or {})
    synthetic_only = set(
        str(item) for item in
        (population.get("synthetic_only_event_ids") or []))
    population_exceptions = {}
    for entry in population.get("exact_named_exceptions") or []:
        if isinstance(entry, dict) and entry.get("event_id"):
            population_exceptions[str(entry["event_id"])] = entry
    buffer_ids = set(
        str(item) for item in
        (result.get("buffer_excluded_event_ids") or []))
    slips_artefact = result.get("repository_slips")
    if not isinstance(slips_artefact, dict) \
            or not isinstance(slips_artefact.get("categories"), dict):
        canonical = result.get("_canonical_slips_document")
        slips_artefact = canonical if isinstance(canonical, dict) else {}
    # Signed finals source and per-final producer judgement,
    # in fixture order, duplicates kept for the census fault.
    finals = []
    judgements = []
    skipped_no_bet_ids = []
    skipped_no_bet_proof = []
    skipped_buffer_ids = []
    for fixture in result.get("fixtures") or []:
        if not isinstance(fixture, dict):
            continue
        final = fixture.get("final_pick")
        if not isinstance(final, dict):
            continue
        for source in (fixture, final):
            disagreement = _alias_disagreement(source)
            if disagreement and disagreement not in identity_reasons:
                identity_reasons.append(disagreement)
        event_id = str(fixture.get("event_id")
                       or fixture.get("eventId")
                       or final.get("event_id")
                       or final.get("eventId") or "").strip()
        if not event_id:
            identity_reasons.append("signed_final_missing_event_id")
            continue
        if event_id in buffer_ids:
            skipped_buffer_ids.append(event_id)
            continue
        applied_row = applied_by_id.get(event_id) or {}
        if applied_row and applied_row.get("verdict") != "SELECTION":
            skipped_no_bet_ids.append(event_id)
            skipped_no_bet_proof.append({
                "event_id": event_id,
                "verdict": applied_row.get("verdict")})
            continue
        final_id = final.get("event_id") or final.get("eventId")
        mismatched = bool(
            isinstance(final_id, str) and final_id.strip()
            and final_id.strip() != event_id)
        signed_fields = (isinstance(final.get("chosen_engine"), str)
                         and bool(final.get("chosen_engine").strip())
                         and isinstance(final.get("market"), str)
                         and bool(final.get("market").strip())
                         and isinstance(final.get("outcome"), str)
                         and bool(final.get("outcome").strip())
                         and isinstance(final.get("odds"), (int, float))
                         and not isinstance(final.get("odds"), bool))
        exception = fixture.get("exception") or final.get("exception")
        if exception is not None and not _d37_exception_valid(
                exception, applied_row, final):
            # Forged fixture or final exception input faults by
            # name; only a recomputed D37 exception excuses.
            mismatched = True
            exception = {"exception_code": "unknown_exception",
                         "event_id": event_id}
        # Peter D37: the builder named exception rides the
        # population census. Pass a valid closed exception into
        # this row and clear synthetic_only for it, so the fresh
        # census agrees with the builder and the board verifier.
        named = population_exceptions.get(event_id)
        if named is not None:
            if _d37_exception_valid(named, applied_row, final):
                exception = named
                synthetic_only.discard(event_id)
            else:
                exception = named
                mismatched = True
        finals.append(dict(final, event_id=event_id))
        judgements.append({
            "event_id": event_id,
            "unstamped": not signed_fields,
            "mismatched": mismatched,
            "exception": exception,
            "exclusion_reason": str(
                applied_row.get("exclusion_reason") or ""),
        })
    for _claim, leg in acr._slip_legs(slips_artefact):
        disagreement = acr.alias_disagreement(leg)
        if disagreement and disagreement not in identity_reasons:
            identity_reasons.append(disagreement)
    # Exact coverage derives from the slips artefact row by
    # row. Population flags alone never claim exact coverage.
    derived = acr.derive_rows(finals, slips_artefact)
    rows = []
    for judgement, row in zip(judgements, derived):
        event_id = judgement["event_id"]
        covered = bool(row["covered"])
        exact = bool(row["exact_covered"])
        exception = judgement["exception"]
        valid_exception = isinstance(exception, dict) and \
            exception.get("exception_code") in acr.CLOSED_EXCEPTIONS
        synthetic = bool(
            event_id in synthetic_only
            or (covered and not exact and not valid_exception))
        if valid_exception or exact:
            # Exact coverage derived from the slips artefact
            # itself, native claims included, is never
            # synthetic only, whatever the adopted pool
            # census recorded before native rows joined.
            synthetic = False
        exclusion = judgement["exclusion_reason"]
        lower_exclusion = exclusion.lower()
        no_lawful_home = (not covered) and any(
            marker in lower_exclusion for marker in (
                "market gone", "kickoff", "buffer",
                "no lawful home", "kicked off"))
        rows.append(dict(row, **{
            "covered": covered,
            "exact_covered": exact,
            "unstamped": bool(judgement["unstamped"]),
            "mismatched": bool(judgement["mismatched"]),
            "synthetic_only": synthetic,
            "no_lawful_home": bool(no_lawful_home),
            "exception": exception,
        }))
    # Separate named hashes always recomputed from the
    # artefacts themselves, never trusted from a caller. The
    # census is built before sidecars are written, so hashing
    # files on disk would bind a stale earlier pass; the
    # in-memory artefacts are this pass.
    hashes = {
        "verdicts": acr.artefact_hash(list(applied)),
        "slips": acr.slips_artefact_hash(slips_artefact),
        "signed_finals": acr.artefact_hash(finals),
    }
    # Bind the census to the governing generation from every
    # artefact that carries one. Disagreement refuses by name;
    # a generation is never invented or backfilled.
    generation_sources = []
    generation_reasons = []
    for source in (result, result.get("_canonical_slips_document"),
                   result.get("repository_slips")):
        if isinstance(source, dict):
            value = source.get("generation_id")
            if isinstance(value, str) and value.strip():
                generation_sources.append(value.strip())
    # One lawful early carryover row rides in the main
    # envelope with the early generation as provenance,
    # 2 Jan 2027. Counting it as a main generation source
    # made the census generation None and withheld the board
    # on generation_missing and generation_mismatch beside
    # the real blockers. Skip only that exact row, proven
    # against the early manifest, never a main fixture and
    # never a stale unflagged row.
    _fixture_ids = {
        str(fixture.get("event_id")
            or fixture.get("eventId") or "").strip()
        for fixture in result.get("fixtures") or []
        if isinstance(fixture, dict)}
    _early_generation = None
    if not early and result.get("run_dir"):
        try:
            import board_generation as _bg
            _early_generation = _bg.current_generation(
                result["run_dir"], early=True)
        except Exception:  # noqa: BLE001 - no exemption then
            _early_generation = None
    for row in applied:
        if isinstance(row, dict):
            if _early_carryover_row(
                    row, _fixture_ids, _early_generation):
                continue
            value = row.get("generation_id")
            if isinstance(value, str) and value.strip():
                generation_sources.append(value.strip())
    if result.get("run_dir"):
        try:
            import board_generation
            value = board_generation.current_generation(
                result["run_dir"], early=early)
            if isinstance(value, str) and value.strip():
                generation_sources.append(value.strip())
            else:
                generation_reasons.append(
                    "generation_manifest_missing")
        except Exception:  # noqa: BLE001 - named below
            generation_reasons.append("generation_manifest_unreadable")
    generation_values = sorted(set(generation_sources))
    generation_id = generation_values[0] \
        if len(generation_values) == 1 else None
    generation_mismatch = len(generation_values) > 1
    booking_allowed = result.get("booking_allowed") is True
    canonical_promoted = (booking_allowed
                          and result.get("withheld") is not True)
    census = acr.fresh_census(
        rows, generation_id, hashes,
        booking_allowed=booking_allowed,
        canonical_promoted=canonical_promoted, now=now)
    census["skipped_no_bet_event_ids"] = skipped_no_bet_ids
    census["skipped_buffer_event_ids"] = skipped_buffer_ids
    census["skipped_no_bet_finals"] = len(skipped_no_bet_ids)
    census["skipped_buffer_finals"] = len(skipped_buffer_ids)
    census["skipped_no_bet_proof"] = skipped_no_bet_proof
    census["census_hash"] = acr.census_hash(census)
    census["recount"] = acr.recount_census(
        census, signed_finals=finals, slips=slips_artefact)
    reasons = acr.withholding_reasons(census)
    if isinstance(census.get("recount"), dict) \
            and not census["recount"].get("ok") \
            and not any(str(value).startswith("census_recount_mismatch:")
                        for value in reasons):
        reasons = list(reasons) + [
            "census_recount_mismatch:%s" % item
            for item in census["recount"].get("mismatches") or []]
    reasons = list(reasons) + [
        fault for fault in census.get("faults") or []
        if fault not in reasons]
    reasons = list(reasons) + [
        reason for reason in identity_reasons
        if reason not in reasons]
    if generation_mismatch:
        reasons = list(reasons) + [
            "generation_mismatch:%s" % ",".join(generation_values)]
    if not generation_values:
        reasons = list(reasons) + ["generation_missing"]
    reasons = list(reasons) + generation_reasons
    reasons = list(dict.fromkeys(reasons))
    census["withholding_reasons"] = reasons
    census["census_hash"] = acr.census_hash(census)
    if reasons:
        # Recompute the booleans after withholding reasons so
        # the census cannot claim booking or promotion beside
        # its own named fault.
        census["booking_allowed"] = False
        census["canonical_promoted"] = False
        census["withheld"] = True
        census["census_hash"] = acr.census_hash(census)
    census["row_source"] = "arbiter_producer.build"
    return census

def _promotion_judge_gate(result):
    """Read the mechanical judge gate for one promotion candidate."""
    try:
        import arbiter_judge
        return arbiter_judge.judge_gate_decision(result)
    except Exception:
        return {"ok": False, "reasons": ["judge_census_malformed"]}


def promotion_allowed(result, slips_built):
    """Whether a built board may promote as bookable.

    Promotion needs zero producer faults, built slips, and
    booking_allowed exactly True. A judge proof spin result
    carries booking_allowed False and withheld True after
    enforce_booking_authority in build, so it can never
    promote as a bookable board however clean the rest is.
    The mechanical judge present-class gate is also read here
    so a caller can never promote around enforcement: a failed
    or malformed census refuses promotion even beside a forged
    booking_allowed True flag.
    """
    if not isinstance(result, dict):
        return False
    summary = result.get("summary") or {}
    if not _promotion_judge_gate(result).get("ok"):
        return False
    try:
        import arbiter_census_recount
        # Pre-promotion: governing generation is minted or
        # adopted at promotion and required by the contract
        # and booking boundaries after stamping.
        if arbiter_census_recount.fresh_census_result_reasons(
                result, require_result_generation=False):
            return False
    except Exception:
        return False
    return summary.get("producer_faults") == 0 \
        and bool(slips_built) \
        and result.get("booking_allowed") is True \
        and result.get("withheld") is not True


PROMOTION_BLOCKED_REASONS = (
    "booking_allowed_false", "withheld_true", "producer_faults_nonzero",
    "slips_not_built", "generation_conflict",
    "slip_coverage_collapsed",
    "arbiter_fresh_census_missing", "arbiter_fresh_census_null",
    "arbiter_fresh_census_invalid_type")


def promotion_contract(result, slips_built, generation_conflict=None):
    """Return the always-present promotion boolean and closed reasons.

    Inputs: producer result dict, whether slips were built, optional
    generation conflict text. Output: {"canonical_promoted": bool,
    "promotion_blocked_reasons": list}. Empty reasons only when
    canonical_promoted is true; never weakens promotion_allowed.
    """
    reasons = []
    if not isinstance(result, dict):
        return {"canonical_promoted": False,
                "promotion_blocked_reasons": ["producer_faults_nonzero"]}
    summary = result.get("summary") or {}
    if result.get("booking_allowed") is not True:
        reasons.append("booking_allowed_false")
    if result.get("withheld") is True:
        reasons.append("withheld_true")
    if summary.get("producer_faults") != 0:
        reasons.append("producer_faults_nonzero")
    if not slips_built:
        reasons.append("slips_not_built")
    if generation_conflict:
        reasons.append("generation_conflict")
    judge_decision = _promotion_judge_gate(result)
    judge_reasons = []
    if not judge_decision.get("ok"):
        judge_reasons = list(judge_decision.get("reasons") or []) \
            or ["judge_gate_failed"]
        reasons.extend(judge_reasons)
    try:
        import arbiter_census_recount
        census_reasons = list(
            arbiter_census_recount.fresh_census_result_reasons(result))
    except Exception:
        census_reasons = ["arbiter_fresh_census_invalid_type"]
    if census_reasons:
        reasons.extend(census_reasons)
    promoted = promotion_allowed(result, slips_built) \
        and not generation_conflict
    if promoted:
        reasons = []
    else:
        # Closed vocabulary plus the named judge reasons and
        # uncovered class names from the mechanical gate.
        _closed = [r for r in PROMOTION_BLOCKED_REASONS
                   if r in reasons]
        _extra = [r for r in list(judge_reasons) + list(census_reasons)
                  if r not in _closed]
        reasons = _closed + _extra
        if not reasons:
            reasons = ["booking_allowed_false"]
    return {"canonical_promoted": bool(promoted),
            "promotion_blocked_reasons": reasons}


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    # A regeneration states its board time through the same
    # environment value the report builder reads for the release
    # gate. Judging future fixtures at the wall clock would empty
    # a frozen replay and misjudge a backdated regeneration. A
    # malformed stated time fails loudly, never falls back.
    stated = os.environ.get("GOAT_REGEN_TIME_WAT")
    now = None
    if stated:
        try:
            now = datetime.fromisoformat(
                stated.replace("Z", "+00:00"))
        except ValueError as exc:
            parser.error(
                "GOAT_REGEN_TIME_WAT is not a valid stated board "
                "time: %r (%s)" % (stated, exc))
        if now.tzinfo is None:
            now = now.replace(tzinfo=WAT)
        now = now.astimezone(WAT)
    names = run_names(args.early)
    if args.held:
        # Held mode returns before source promotion and every
        # canonical write below. Booking, delivery, journal,
        # receipt, scheduler, and network surfaces are never
        # reached from this path.
        try:
            result, _rows, _selected = build(
                args.run_dir, now=now,
                future_only=not args.all_fixtures,
                checker=None, early=args.early,
                board_type=args.board_type, held=True)
        except NeedsOddsRefresh as exc:
            print(json.dumps({
                "held": True, "needs_odds_refresh": True,
                "codes": [], "code_count": 0,
                "booking_allowed": False, "withheld": True,
                **exc.details}, sort_keys=True, default=str))
            return 2
        except FileNotFoundError as exc:
            raise ValueError(
                "held input missing, refusing before any "
                "canonical write: %s" % exc.filename) from exc
        print(json.dumps({
            "held": True, "codes": [], "code_count": 0,
            "booking_allowed": False, "withheld": True,
            "judge_line": result.get("judge_line"),
            "summary": result.get("summary"),
            "reconciliation": result.get("reconciliation"),
            "board_verification": {
                key: (result.get("board_verification") or {}).get(key)
                for key in ("ok", "withheld", "booking_allowed",
                            "counts")},
        }, sort_keys=True, default=str))
        return 0
    source_envelope, kept_source = _source_envelope(
        args.run_dir, args.early)
    try:
        if board_generation.current_generation(
                args.run_dir, early=args.early) is None:
            # Standalone producer run: mint the provisional
            # generation before building, so the census binds
            # to a real governing identity from the start.
            board_generation.begin_generation(
                args.run_dir, early=args.early,
                run_date=os.path.basename(
                    os.path.abspath(args.run_dir)))
    except Exception:  # noqa: BLE001 - census faults by name
        pass
    judge_environ = _judge_environ_from_args(
        args, dict(os.environ))
    try:
        result, rows, selected = build(
            args.run_dir, now=now,
            future_only=not args.all_fixtures,
            checker=arbiter_judge.default_judge_checker(
                environ=judge_environ),
            early=args.early, board_type=args.board_type)
    except NeedsOddsRefresh as exc:
        print(json.dumps({
            "needs_odds_refresh": True, "codes": [],
            "code_count": 0, "booking_allowed": False,
            "withheld": True, **exc.details},
            sort_keys=True, default=str))
        return 2
    slips_document = result.pop("_canonical_slips_document", {})
    slips_built = (result.get("repository_slips") or {}).get(
        "status") == "built" and bool(slips_document.get("slips"))
    will_promote = promotion_allowed(result, slips_built)
    run_date = os.path.basename(os.path.abspath(args.run_dir))
    previous_generation = None
    generation_conflict = None
    if will_promote and kept_source:
        try:
            previous_generation = (
                board_generation.generation_id(source_envelope)
                or board_generation.current_generation(
                    args.run_dir, early=args.early))
        except board_generation.GenerationConflict as exc:
            will_promote = False
            generation_conflict = str(exc)
    if will_promote and kept_source and previous_generation:
        # Validate enrichment before the manifest rotates, so a
        # third-generation record refuses with manifest and
        # enrichment unchanged and a fixed retry can succeed.
        try:
            board_generation.validate_enrichment_refresh(
                args.run_dir, early=args.early,
                previous_generation=previous_generation)
        except board_generation.GenerationConflict as exc:
            will_promote = False
            generation_conflict = str(exc)
    if will_promote:
        # Scan every record promotion would stamp or carry before
        # the manifest rotates. A recorded conflict anywhere
        # inside source, result or slips means no promotion and
        # no clean identity, with sidecars written for audit.
        pre_conflict = (
            board_generation.find_generation_conflict(
                source_envelope, "source envelope")
            or board_generation.find_generation_conflict(
                result, "arbiter result")
            or board_generation.find_generation_conflict(
                slips_document, "slips document"))
        if pre_conflict:
            will_promote = False
            generation_id = None
            generation_conflict = pre_conflict
    if will_promote:
        try:
            generation_id = board_generation.promote_generation(
                args.run_dir, early=args.early, run_date=run_date,
                source_doc=source_envelope, kept_source=kept_source)
            if kept_source and previous_generation:
                board_generation.refresh_enrichment_identity(
                    args.run_dir, early=args.early,
                    previous_generation=previous_generation,
                    generation=generation_id)
        except board_generation.GenerationConflict as exc:
            will_promote = False
            generation_id = None
            generation_conflict = str(exc)
    elif generation_conflict:
        generation_id = None
    else:
        try:
            generation_id = board_generation.resolve_generation(
                source_envelope, run_dir=args.run_dir,
                early=args.early)
        except board_generation.GenerationConflict as exc:
            # A failed attempt records the conflict on its
            # sidecars for audit. It never promotes a canonical
            # board and never crashes before writing proof.
            generation_id = None
            generation_conflict = str(exc)
    if generation_conflict:
        result["generation_conflict"] = generation_conflict
        if isinstance(result.get("repository_slips"), dict):
            result["repository_slips"]["generation_conflict"] = \
                generation_conflict
    # The census was first built before generation promotion.
    # Rebuild it bound to the resolved governing generation so
    # a promoted board never carries a provisional census.
    result["generation_id"] = generation_id
    result["run_dir"] = args.run_dir
    slips_document["generation_id"] = generation_id
    result["_canonical_slips_document"] = slips_document
    try:
        result["arbiter_fresh_census"] = fresh_census_from_result(
            result, applied=apply_to_verdicts(result, rows, now=now),
            now=now, early=args.early)
        _fresh_reasons = result["arbiter_fresh_census"].get(
            "withholding_reasons") or []
        result["arbiter_fresh_census_blocked"] = list(_fresh_reasons)
        if _fresh_reasons:
            result["booking_allowed"] = False
            result["withheld"] = True
    except Exception as exc:  # noqa: BLE001 - fail closed
        result["arbiter_fresh_census"] = {
            "withheld": True,
            "withholding_reasons": [
                "census_build_failed:%s" % type(exc).__name__],
            "rows": [], "counts": {}}
        result["arbiter_fresh_census_blocked"] = list(
            result["arbiter_fresh_census"]["withholding_reasons"])
        result["booking_allowed"] = False
        result["withheld"] = True
    result.pop("_canonical_slips_document", None)
    if result.get("arbiter_fresh_census_blocked") \
            or result.get("booking_allowed") is not True \
            or result.get("withheld"):
        # A rebuild fault stops canonical promotion too, not
        # only booking: canonical files never write beside a
        # withheld census.
        will_promote = False
    _promotion = promotion_contract(
        result, slips_built,
        generation_conflict if not will_promote or generation_conflict
        else None)
    result.update(_promotion)
    board_generation.stamp_document(result, generation_id)
    if isinstance(result.get("repository_slips"), dict):
        result["repository_slips"]["generation_id"] = generation_id
    if isinstance(source_envelope, dict) and not kept_source:
        # First promotion binds the kept pre-Arbiter source to the
        # promoted generation. A kept-source rerun rotates to a new
        # generation and the kept source keeps its older identity
        # as provenance. It is never restamped as the new board.
        board_generation.stamp_document(
            source_envelope, generation_id)
    record_path = os.path.join(args.run_dir, names["record"])
    verdicts_path = os.path.join(
        args.run_dir, names["verdicts_sidecar"])
    _write_json(record_path, result)
    applied = apply_to_verdicts(result, rows, now=now)
    stamp_board_provenance(applied, now=now, early=args.early)
    # Lane 133: the promoted rows carry the envelope generation
    # identity, so agreement judges the board bytes the producer
    # actually wrote instead of a fixture-only shape.
    if generation_id:
        # The lawful early carryover row keeps its early
        # generation as provenance, 2 Jan 2027. Restamping it
        # with the main generation would erase where that
        # fixture was decided and make the next census read a
        # main row that no main fixture backs.
        _main_fixture_ids = {
            str(fixture.get("event_id")
                or fixture.get("eventId") or "").strip()
            for fixture in result.get("fixtures") or []
            if isinstance(fixture, dict)}
        _early_gen = None
        if not args.early:
            try:
                _early_gen = board_generation.current_generation(
                    args.run_dir, early=True)
            except Exception:  # noqa: BLE001 - no exemption then
                _early_gen = None
        for applied_row in applied:
            if isinstance(applied_row, dict) and not (
                    _early_carryover_row(
                        applied_row, _main_fixture_ids,
                        _early_gen)):
                applied_row["generation_id"] = generation_id
        # The nested Double Chance cover stamps bind the same
        # promoted generation in the same write, so no final
        # ships with an interim snapshot-only binding beside
        # a generation row.
        bind_double_chance_cover_generation(applied, generation_id)
    for applied_row in applied:
        applied_row["exclusion_reason"] = (
            result.get("exclusion_reasons") or {}).get(
                str(applied_row.get("eventId")))
    _write_json(verdicts_path, {
        "generation_id": generation_id,
        "generation_conflict": generation_conflict,
        "verdicts": applied})
    slips_path = os.path.join(args.run_dir, names["slips_sidecar"])
    _write_json(slips_path, result.get("repository_slips") or {})
    # Per-fixture judge ledger sidecar with reconciled counts and named
    # degraded causes; written before any canonical promotion so a
    # withheld or faulted pass still carries its ledger for audit.
    try:
        import judge_ledger as _judge_ledger
    except Exception:  # package style import fallback
        from files import judge_ledger as _judge_ledger
    _judge_ledger.write_ledger(
        args.run_dir, result, generation_id=generation_id,
        early=bool(args.early))
    # Promote the finals into the canonical files every consumer
    # reads: report, checklist, release gate, booker and telegram.
    # Sidecars alone shipped the pre-Arbiter board on 23 Dec 2026.
    # Producer faults or a failed slip build fail closed: sidecars
    # stand for audit and the canonical board is left untouched.
    promoted = False
    if will_promote:
        if not kept_source:
            _write_json(
                os.path.join(args.run_dir, names["pre"]),
                source_envelope)
        canonical = dict(source_envelope) if isinstance(
            source_envelope, dict) else {}
        canonical["verdicts"] = applied
        canonical["fixture_universe"] = [
            str(row.get("eventId") or row.get("event_id"))
            for row in applied if isinstance(row, dict)]
        canonical["arbiter_promoted"] = True
        canonical["arbiter_promoted_at_wat"] = (
            result.get("generated_at_wat"))
        canonical["arbiter_source"] = names["pre"]
        board_generation.strip_generation_keys(canonical)
        canonical["generation_id"] = generation_id
        _write_json(os.path.join(args.run_dir, names["verdicts"]),
                    canonical)
        slips_document["date"] = canonical.get("date")
        slips_document["generated_at"] = (
            result.get("generated_at_wat"))
        slips_document["arbiter_promoted"] = True
        slips_document["arbiter_promoted_at_wat"] = (
            result.get("generated_at_wat"))
        slips_document["arbiter_source"] = names["pre"]
        slips_document["pool"] = "arbiter_final_picks_only"
        board_generation.strip_generation_keys(slips_document)
        slips_document["generation_id"] = generation_id
        _write_json(os.path.join(args.run_dir, names["slips"]),
                    slips_document)
        # Native artefact beside the canonical files,
        # stamped with the promoted generation, 2 Jan
        # 2027, so the booking caller books the same
        # native population the promotion gate counted.
        # Security review, same day: this file is the
        # canonical booking input, so it writes only on a
        # promoted main pass. A withheld or early pass
        # never overwrites the population a promoted
        # board counted. The report phase reuses this
        # artefact for the same generation instead of
        # rerunning Oracle and risking a different
        # population.
        _native_artefact = result.get(
            "oracle_native_artefact")
        if isinstance(_native_artefact, dict) \
                and not args.early:
            _native_artefact = dict(_native_artefact)
            _native_artefact["generation_id"] = generation_id
            _write_json(os.path.join(
                args.run_dir,
                "oracle_native_categories.json"),
                _native_artefact)
        promoted = True
        # Lane 112: bind the Arbiter record to the promoted
        # board content. The record was first written before the
        # canonical files, so stamp the content fingerprint of
        # the promoted verdicts and slips and rewrite the record.
        # A later selection change makes this record superseded
        # under release gate composition.
        result["board_content_fingerprint"] = \
            board_generation.board_content_fingerprint(
                canonical, slips_document)
        # Producer stamping phase one (lane 133), after
        # promotion: the generation identity lives on the
        # envelope, and the judged board is the canonical
        # verdicts and slips documents just written. A stamp
        # failure withholds by name and the summary must not
        # claim a promoted bookable board.
        try:
            import generation_producers as _generation_producers
            import hashlib as _hashlib
            _judged_hashes = {}
            for _key, _filename in (
                    ("verdicts", names["verdicts"]),
                    ("slips", names["slips"])):
                _artefact_path = os.path.join(
                    args.run_dir, _filename)
                if os.path.isfile(_artefact_path):
                    with open(_artefact_path, "rb") as _fh:
                        _judged_hashes[_key] = _hashlib.sha256(
                            _fh.read()).hexdigest()
            result["board_verification"] = \
                _generation_producers.record_gate_at_source(
                    "arbiter_verifier",
                    result.get("board_verification") or {},
                    generation_id=generation_id,
                    ledger_path=os.path.join(
                        args.run_dir,
                        _generation_producers.LEDGER_NAME),
                    producer=_generation_producers.PRODUCERS[
                        "arbiter_verifier"],
                    judged_board_fingerprint_sha256=
                    _generation_producers.
                    judged_board_fingerprint(
                        canonical, slips_document),
                    judged_artefact_sha256=_judged_hashes)
        except Exception as _stamp_exc:  # noqa: BLE001
            _verdict = dict(result.get("board_verification")
                            or {})
            _verdict["ok"] = False
            _verdict["withheld"] = True
            _verdict["booking_allowed"] = False
            _verdict.setdefault("failures", []).append({
                "code": "producer_stamp_failed",
                "detail": "%s: %s" % (
                    type(_stamp_exc).__name__, _stamp_exc)})
            result["board_verification"] = _verdict
            result["booking_allowed"] = False
            result["withheld"] = True
            result.update(promotion_contract(
                result, slips_built, "producer_stamp_failed"))
            promoted = False
        _write_json(record_path, result)
    print(json.dumps({"mode": "live", "future_fixtures": result["future_fixtures"],
                      "chosen": result["summary"]["chosen"],
                      "chosen_goat": result["summary"]["chosen_goat"],
                      "chosen_oracle":
                          result["summary"]["chosen_oracle"],
                      "oracle_picks": result["summary"]["oracle_picks"],
                      "oracle_no_picks":
                          result["summary"]["oracle_no_picks"],
                      "copied_producer_cards":
                          result["oracle_contract"][
                              "copied_producer_cards"],
                      "model_fact_checks_ran":
                          result["summary"]["model_fact_checks_ran"],
                      "deterministic_fallbacks":
                          result["summary"]["deterministic_fallbacks"],
                      "judge_fallback_causes":
                          result["summary"]["judge_fallback_causes"],
                      "judge_census":
                          result["summary"].get("judge_census"),
                      "judge_present_class_census":
                          result["summary"].get(
                              "judge_present_class_census"),
                      "factcheck_failed":
                          result["summary"]["factcheck_failed"],
                      "producer_faults": result["summary"]["producer_faults"],
                      "agreements": result["summary"]["agreements"],
                      "booking_allowed": result["booking_allowed"],
                      "canonical_promoted": promoted,
                      "record": record_path, "verdicts": verdicts_path}, indent=1))
    return 0 if promoted else 2


if __name__ == "__main__":
    raise SystemExit(main())
