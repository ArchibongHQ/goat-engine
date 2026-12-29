#!/usr/bin/env python3
"""One-fixture proof harness (Peter approved proceed, 29 Dec 2026).

Purpose: prove the board shape end to end on exactly one fixture
without booking anything. Booking is mocked, mints nothing, and the
codes count is always zero. Enrichment gaps are named
"Not publicly available" at weight zero, never invented, per Peter's
corrected AI Mode rule. Featured 12 renders first, then exactly the
51 adopted rows from the report contract. Broken inputs refuse by
name instead of producing a partial board.

Inputs: one fixture dict with a Sportradar eventId, an enrichment
census dict, and a signed final selection or a No bet with reason.
Outputs: a proof dict, or a refusal dict naming every defect found.
Failure behaviour: never raises on bad input, never books, never
mints a code, never touches the network.
"""
from copy import deepcopy
import re

import build_report
import featured12_builder

GAP_DISPLAY = "Not publicly available"
BANNED_MARKETS = ("under", "gg no", "btts no", "both teams to score no")
GAP_STATES = ("unavailable","quarantined","pending","claimed","answered","expired","missing","malformed","unknown","not publicly available","")
ACCEPTED_STATES = ("accepted","joined","consumed","measured","available","ok")

def _norm_market(m):
    return re.sub(r"[^a-z0-9.]+"," ",str(m).lower()).strip()

def _is_banned(market):
    m=_norm_market(market)
    if "both halves under 1.5 no" in m: return False
    if "both halves under 1.5 yes" in m: return True
    return any(b in m for b in BANNED_MARKETS)


def _refusal(reasons):
    """Build a named refusal. Codes stay zero, nothing booked."""
    return {
        "ok": False,
        "refused": True,
        "reasons": list(reasons),
        "codes": {},
        "codes_count": 0,
        "booked": False,
        "booking": "mocked",
    }


def mock_book(rows):
    """Mock booking. Mints nothing, returns zero codes by design.

    Inputs: board rows. Outputs: booking record with empty codes.
    Failure behaviour: none, it cannot book even if asked.
    """
    return {
        "booking": "mocked",
        "booked": False,
        "codes": {},
        "codes_count": 0,
        "rows_seen": len(rows or []),
        "note": "One-fixture proof: booking mocked, no code minted.",
    }


def _census_gaps(census):
    """Return named gaps from a census dict, weight zero each."""
    gaps = []
    fields = census.get("fields") if isinstance(census, dict) else None
    if isinstance(fields, dict):
        items = sorted(fields.items())
    elif isinstance(fields, list):
        items = [(str(i), f) for i, f in enumerate(fields)]
    else:
        items = []
    for name, field in items:
        if not isinstance(field, dict):
            gaps.append({"field": name, "display": GAP_DISPLAY,
                         "weight": 0, "state": "malformed"})
            continue
        state = str(field.get("state") or field.get("basis") or "")
        if state.lower() not in ACCEPTED_STATES:
            gaps.append({
                "field": str(field.get("field") or name),
                "display": GAP_DISPLAY,
                "weight": 0,
                "state": state.lower() or "missing",
            })
    return gaps


def run_one_fixture_proof(fixture, census, final):
    """Run the one-fixture proof.

    Inputs: fixture dict (Sportradar eventId required), census dict
    (enrichment must have run for this fixture), final dict (signed
    selection or No bet with reason).
    Outputs: proof dict with featured 12 first, exactly 51 adopted
    rows, named gaps, mocked booking, codes zero. Or a refusal dict
    naming every defect.
    Failure behaviour: refuses by name on missing identity, census
    for another fixture, unsigned final, banned market, or a final
    for a different fixture. Never books, never mints.
    """
    reasons = []
    if not isinstance(fixture, dict) or not fixture:
        reasons.append("fixture_missing")
        fixture = {}
    event_id = str(fixture.get("eventId") or fixture.get("event_id")
                   or "")
    if not event_id:
        reasons.append("fixture_event_id_missing")
    if fixture.get("simulated") or fixture.get("srl"):
        reasons.append("simulated_fixture_banned")

    if not isinstance(census, dict) or not census:
        reasons.append("enrichment_census_missing")
        census = {}
    census_event = str(census.get("eventId")
                       or census.get("event_id") or "")
    if census and not census_event:
        reasons.append("census_event_id_missing")
    elif census_event and event_id and census_event != event_id:
        reasons.append("census_fixture_mismatch")
    if census and not census.get("enrichment_ran", True):
        reasons.append("enrichment_not_run")

    if not isinstance(final, dict) or not final:
        reasons.append("signed_final_missing")
        final = {}
    no_bet = bool(final.get("no_bet"))
    final_event_all = str(final.get("eventId") or final.get("event_id") or "")
    if final and not final_event_all:
        reasons.append("final_event_id_missing")
    elif final_event_all and event_id and final_event_all != event_id:
        reasons.append("final_fixture_mismatch")
    if no_bet and not str(final.get("reason") or "").strip():
        reasons.append("no_bet_reason_missing")
    if not no_bet and final:
        if not final.get("signed"):
            reasons.append("final_not_signed")
        market = str(final.get("market") or "").strip().lower()
        if not market:
            reasons.append("final_market_missing")
        elif _is_banned(market):
            reasons.append("banned_market:" + market)

    if reasons:
        return _refusal(reasons)

    gaps = _census_gaps(census)
    featured = [{
        "key": cat[0],
        "name": cat[1],
        "legs": [],
        "empty_reason": ("No bet: " + str(final.get("reason"))
                         if no_bet else
                         "One fixture only, thin ships short"),
        "code": None,
    } for cat in featured12_builder.CATS]
    adopted = build_report.ensure_report51_slips([])
    if not no_bet:
        leg = {"event_id": event_id, "eventId": event_id,
               "market": final.get("market"), "odds": final.get("odds"),
               "signed": True, "source": "signed_final"}
        # Place signed final into rows: first adopted row carries it.
        if adopted:
            row = dict(adopted[0]); row["legs"]=[leg]
            row.pop("empty_reason",None); adopted[0]=row
    if len(featured) != 12:
        return _refusal(["featured_shape_broken:%d" % len(featured)])
    if len(adopted) != 51:
        return _refusal(["adopted51_shape_broken:%d" % len(adopted)])

    rows = featured + adopted
    booking = mock_book(rows)
    return {
        "ok": True,
        "refused": False,
        "event_id": event_id,
        "fixture": deepcopy(fixture),
        "final": deepcopy(final),
        "no_bet": no_bet,
        "gaps": gaps,
        "gap_display": GAP_DISPLAY,
        "gap_weight": 0,
        "featured_12": featured,
        "adopted_51": adopted,
        "row_order": ["featured_12", "adopted_51"],
        "rows_total": len(rows),
        "booking": booking,
        "booked": False,
        "codes": {},
        "codes_count": 0,
    }
