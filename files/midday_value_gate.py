#!/usr/bin/env python3
"""Canonical midday value gate (F-232).

Gates every booked leg on the DELIVERED board (run-root slips.json /
verdicts.json) against live midday odds (midday/odds/midday_odds.json),
per plan section 6 as updated 2 Dec 2026 (rule 9):

- DROP a booked leg only on INFORMATION (delta slice D, 14 Dec 2026):
  team news invalidates it, OR its market is no longer offered.
  Midday may drop on information, never price-only: a price move is
  the market repricing, not new facts about the fixture, and the
  morning pick was made on the story, not on holding an edge.
- FLAG-ONLY on price alone: edge was >= +3 at booking and is < +3
  live (status edge_below_gate_live), or the price moved >15%
  against us. The leg stays booked; the flag is the record.
- Legs already below the gate at booking (edge < +3, incl. Tier 1 Over 1.5
  legs whose raw_edge is None) are recorded booked_below_gate, never
  dropped on edge.
- Legs whose fixture already kicked off have no live odds: recorded
  kicked_off_no_live_odds, no action.
- Legs whose event has not reached the midday fetch yet (S4 19411 storm):
  recorded no_live_odds_yet — the gate is PENDING for them, not passed.

Canonical landing of the fixes first made in the dated per-day copies
(value_gate_6dec.py, value_gate_7dec.py). Finding F-232
(findings_register.md): the pre-fix gate mis-fired DROP on three 7 Dec
legs (Mirandes, Karagumruk, Al Qadsiah) and two more on the second run
(Al Wasl, Sepsi), all false alarms caught on re-derivation before any
re-booking. The same defect fired on 6 Dec (Asteras Tripolis 2nd Half DC,
gate -44.4 vs true ~+24).

The five F-232 fixes, all in this module:

(a) Double Chance EV-basis legs use P = raw_prob/100 (the not-lose
    probability). The verdict's p_win is the underlying half/full-time
    win probability, NOT the DC outcome probability — using it gives a
    large negative live edge even when the price has not moved.
(b) 1X2-1UP legs (market 60200) use the implied basis, matching their
    booking edge (raw_prob - margin-removed implied). The EV formula
    with p_win contradicts the booking edge even at unchanged odds.
(c) Implied-basis legs use raw_prob - live_implied with both in PERCENT
    (raw_prob is stored as a percent, e.g. 80.6). The old
    raw_prob*100 - live_implied mixed units (Bnei Yehuda live_edge
    7976.1; true -3.3).
(d) DC implied-basis legs derive the live implied from the 1X2 market
    (market 83 for 2nd-Half DC, market 1 for full-time DC): P(X2) =
    1 - P(Home), 1X = 1 - P(Away), 12 = 1 - P(Draw). Margin-removing
    over the three overlapping DC outcomes is meaningless.
(e) Booking-edge fallback: a leg borrows the verdict's edge only when
    the leg IS the verdict's pick (same market_id + specifier +
    outcome). A non-pick leg (e.g. a Tier 1 Over 1.5 leg reused on a
    composite slip whose pick is Over 2.5) computes its booking edge
    from the morning S4 probability fields for its own market, or is
    left unknown (booked_below_gate).

One latent defect in the 7 Dec run-folder copy, fixed here: its
pick-fallback computed raw_prob - implied_prob * 100, but implied_prob
is stored as a PERCENT (e.g. 63.0), so the * 100 was wrong. The branch
never fired on 7 Dec (every pick leg carried a raw_edge), so the final
7 Dec outcome is unchanged; the canonical form is raw_prob -
implied_prob, both percent.

Known limitation, unchanged from the run-folder copies: the generic
EV branch (non-DC, non-1UP, EV basis — DNB legs) uses the verdict's
p_win. That is correct for pick legs, which is every DNB leg in
practice; a non-pick DNB leg would borrow the pick's p_win. If such
a leg ever appears, fix (e)'s rule should be extended to p_win too.

Market matching is the Oracle booking identity (16 Dec 2026): exact
market name + specifier + outcome, never market_id. SportyBet
reassigns ids between analysis and booking (Handicap analysed under
id 14/20, live under id 16, same name/specifier/outcome); matching on
id DROPped three delivered legs whose product was still offered.
Two exact triples is ambiguous: PENDING, never a guess. No exact
triple = market no longer offered = DROP. An event absent from
midday_odds.json = not yet fetched = PENDING, never a drop.

This module is pure logic plus a thin CLI: gate_board() takes loaded
data structures and returns the gate + flags dicts; main() reads a run
folder and writes midday/value_gate.json and midday/midday_flags.json
in the same shape the dated copies wrote, so downstream consumers are
unaffected.

Run: python3 midday_value_gate.py --run-dir <run folder>
  (from anywhere; --run-dir defaults to the current directory)
"""
import argparse
import json
import os
from datetime import datetime, timezone, timedelta

VALUE_GATE_THRESHOLD = 3.0
MOVE_FLAG_PCT = -15.0
MARKET_1UP = "60200"
# Information-only midday drops (14 Dec 2026): these statuses, and
# only these, may carry action DROP. Price statuses flag.
INFORMATION_DROP_STATUSES = ("news_invalidates",
                             "market_no_longer_offered")
PRICE_ONLY_STATUSES = ("edge_below_gate_live", "price_moved_over_15pct")


def assert_information_only_drops(rows):
    """Guard: raise if any row DROPs for a price-only (or unknown)
    reason. Wired into gate_board so a future edit cannot quietly
    reintroduce price-only midday drops."""
    bad = [(r.get("eventId"), r.get("status")) for r in rows or []
           if r.get("action") == "DROP"
           and r.get("status") not in INFORMATION_DROP_STATUSES]
    if bad:
        raise ValueError(
            "midday price-only DROP forbidden (information-only rule): "
            "%r" % (bad,))
    return rows
# Double Chance market id -> the 1X2 market its live implied is derived from.
DC_1X2_SOURCE = {"85": "83", "10": "1"}

WAT = timezone(timedelta(hours=1))


def norm_spec(s):
    return "" if s is None else str(s)


def margin_removed_implied(outcomes, outcome_desc):
    """Margin-removed implied % of one outcome within its market."""
    inv = {}
    for desc, odds in (outcomes or {}).items():
        try:
            o = float(odds)
        except (TypeError, ValueError):
            continue
        if o and o > 1.0:
            inv[desc] = 1.0 / o
    if outcome_desc not in inv or not inv:
        return None
    total = sum(inv.values())
    if total <= 0:
        return None
    return inv[outcome_desc] / total * 100.0


def s4_prob_map_from_data(data):
    """{(market_id, specifier, outcome_desc): probability} from S4 data.

    Uses SportyBet's own 'probability' fields (margin-removed, as
    fractions). Returns {} when the data has no markets list.
    """
    mkts = None

    def find(o):
        nonlocal mkts
        if mkts is not None:
            return
        if isinstance(o, dict):
            if isinstance(o.get("markets"), list):
                mkts = o["markets"]
                return
            for vv in o.values():
                find(vv)
        elif isinstance(o, list):
            for vv in o:
                find(vv)

    find(data)
    out = {}
    for m in mkts or []:
        for o in m.get("outcomes") or []:
            try:
                p = float(o.get("probability"))
            except (TypeError, ValueError):
                continue
            out[(str(m.get("id")), norm_spec(m.get("specifier")), o.get("desc"))] = p
    return out


def s4_prob_map(path):
    """s4_prob_map_from_data() for a file; {} when absent/unparseable."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return s4_prob_map_from_data(data)


def dc_implied_from_1x2(prob_map, outcome, source_market="83"):
    """Margin-removed implied % of a Double Chance outcome, via a 1X2
    market's probabilities: X2 = 1 - P(Home), 1X = 1 - P(Away),
    12 = 1 - P(Draw). source_market "83" = 2nd Half 1X2 (for market-85
    legs), "1" = full-time 1X2 (for market-10 legs). Returns None when
    the source market is absent. (Margin-removing over the DC outcomes
    themselves is meaningless — they overlap.)"""
    home = prob_map.get((source_market, "", "Home"))
    draw = prob_map.get((source_market, "", "Draw"))
    away = prob_map.get((source_market, "", "Away"))
    if home is None or draw is None or away is None:
        return None
    if outcome == "Draw or Away":
        return (1.0 - home) * 100.0
    if outcome == "Home or Draw":
        return (1.0 - away) * 100.0
    if outcome == "Home or Away":
        return (1.0 - draw) * 100.0
    return None


def leg_is_pick(leg, verdict):
    """True when the leg is the verdict's pick: same market name,
    specifier and outcome (Oracle identity, never market_id)."""
    return (
        str(leg.get("market") or "") == str(verdict.get("market") or "")
        and bool(leg.get("market"))
        and norm_spec(leg.get("specifier")) == norm_spec(verdict.get("specifier"))
        and leg.get("outcome") == verdict.get("outcome")
    )


def booking_edge(leg, verdict, morning_prob=None):
    """Booking edge for a leg (fix (e)).

    leg raw_edge, else — only when the leg IS the verdict's pick — the
    verdict raw_edge, else raw_prob - implied_prob (both percent). A
    non-pick leg must NOT borrow the pick's edge: compute it from the
    morning S4 probability for the leg's own market (fraction ->
    percent), else None (unknown -> booked_below_gate).
    """
    edge = leg.get("raw_edge")
    is_pick = leg_is_pick(leg, verdict or {})
    if edge is None and is_pick:
        edge = (verdict or {}).get("raw_edge")
    if (
        edge is None
        and is_pick
        and isinstance(leg.get("raw_prob"), (int, float))
        and isinstance((verdict or {}).get("implied_prob"), (int, float))
    ):
        edge = leg["raw_prob"] - verdict["implied_prob"]
    if edge is None and not is_pick and isinstance(leg.get("raw_prob"), (int, float)):
        p_book = (morning_prob or {}).get(
            (leg.get("market_id"), leg.get("specifier"), leg.get("outcome"))
        )
        if p_book is not None:
            edge = leg["raw_prob"] - p_book * 100.0
    return edge


def live_edge(leg, verdict, live_outcomes, midday_prob=None):
    """Live edge for a leg against live market outcomes (fixes (a)-(d)).

    Returns (live_edge, live_implied_pct, no_live_implied). live_edge
    is None when it cannot be computed (no live implied and no EV
    inputs); no_live_implied is True only for an implied-basis DC leg
    whose 1X2 source market is missing.
    """
    verdict = verdict or {}
    edge_basis = verdict.get("edge_basis")
    p_win = verdict.get("p_win")
    raw_prob = leg.get("raw_prob")
    live_implied = margin_removed_implied(live_outcomes, leg.get("outcome"))
    live_odds = None
    try:
        live_odds = float((live_outcomes or {}).get(leg.get("outcome")))
    except (TypeError, ValueError):
        live_odds = None
    is_dc = "Double Chance" in (leg.get("market") or "")
    is_1up = str(leg.get("market_id")) == MARKET_1UP
    if is_1up and isinstance(raw_prob, (int, float)) and live_implied is not None:
        # Fix (b): booking edge for 1UP legs is implied-basis; keep the
        # same basis live.
        return raw_prob - live_implied, live_implied, False
    if is_dc and edge_basis == "EV" and isinstance(raw_prob, (int, float)):
        # Fix (a): the DC outcome probability is the not-lose raw_prob,
        # not the verdict's p_win.
        p_dc = raw_prob / 100.0
        if p_dc > 0 and live_odds:
            return p_dc * (live_odds - 1.0 / p_dc) * 100.0, live_implied, False
        return None, live_implied, False
    if is_dc and isinstance(raw_prob, (int, float)):
        # Fix (d): derive the live implied from the 1X2 market.
        src = DC_1X2_SOURCE.get(str(leg.get("market_id")))
        dc_live = (
            dc_implied_from_1x2(midday_prob or {}, leg.get("outcome"), src)
            if src is not None
            else None
        )
        if dc_live is not None:
            return raw_prob - dc_live, dc_live, False
        return None, live_implied, True
    if edge_basis == "EV" and isinstance(p_win, (int, float)) and p_win > 0 and live_odds:
        # Rule-25 EV method, DNB/DC: same model p_win, live odds.
        return p_win * (live_odds - 1.0 / p_win) * 100.0, live_implied, False
    if isinstance(raw_prob, (int, float)) and live_implied is not None:
        # Fix (c): raw_prob is a PERCENT (e.g. 80.6), not a fraction.
        return raw_prob - live_implied, live_implied, False
    return None, live_implied, False


def gate_leg(leg, verdict, live_event, news_invalidates, morning_prob,
             midday_prob, now):
    """Gate one unique booked leg. Returns the row dict (same shape as
    the dated copies wrote). live_event is None when the event has not
    reached the midday fetch yet."""
    verdict = verdict or {}
    edge = booking_edge(leg, verdict, morning_prob)
    ko = None
    try:
        ko = datetime.fromisoformat(leg["kickoff_wat"])
    except (TypeError, ValueError):
        ko = None
    row = dict(leg)
    row.update({
        "booking_edge": (round(edge, 1) if isinstance(edge, (int, float)) else None),
        "edge_basis": verdict.get("edge_basis"),
        "live_odds": None, "live_edge": None, "live_implied_pct": None,
        "move_pct": None, "move_flag_15pct": False,
        "news_invalidates": bool(news_invalidates),
        "bind": None, "status": None, "action": None,
        "gate_pass_live": None,
        "gate_pass_booking": (edge >= VALUE_GATE_THRESHOLD)
        if isinstance(edge, (int, float)) else None,
    })
    if ko is not None and ko <= now:
        row.update({"status": "kicked_off_no_live_odds",
                    "bind": "no_live_odds", "action": "no_action"})
        return row
    if live_event is None or "error" in (live_event or {}):
        row.update({"status": "no_live_odds_yet",
                    "bind": "not_fetched", "action": "pending"})
        return row
    exact = [m for m in live_event.get("markets") or []
             if isinstance(m, dict)
             and str(m.get("name") or "") == str(leg.get("market") or "")
             and bool(leg.get("market"))
             and norm_spec(m.get("specifier")) == leg["specifier"]
             and leg["outcome"] in (m.get("outcomes") or {})]
    if len(exact) > 1:
        row.update({"status": "ambiguous_exact_triple",
                    "bind": "ambiguous_exact_triple", "action": "pending"})
        return row
    if not exact:
        row.update({"status": "market_no_longer_offered",
                    "bind": "no_market", "action": "DROP"})
        return row
    market = exact[0]
    row["bind"] = "exact_triple"
    row["bound_market_id"] = str(market.get("id")) \
        if market.get("id") is not None else None
    if row["bound_market_id"] != leg.get("market_id"):
        row["market_id_corrected_from"] = leg.get("market_id")
    outs = market.get("outcomes") or {}
    if outs.get(leg["outcome"]) is None:
        row.update({"status": "market_no_longer_offered",
                    "bind": "no_outcome", "action": "DROP"})
        return row
    try:
        live_odds = float(outs[leg["outcome"]])
    except (TypeError, ValueError):
        row.update({"status": "market_no_longer_offered",
                    "bind": "bad_live_odds", "action": "DROP"})
        return row
    row["live_odds"] = live_odds
    if isinstance(leg.get("analysed_odds"), (int, float)) and leg["analysed_odds"]:
        row["move_pct"] = round(
            (live_odds - leg["analysed_odds"]) / leg["analysed_odds"] * 100.0, 1)
        row["move_flag_15pct"] = row["move_pct"] <= MOVE_FLAG_PCT
    edge_live, live_implied, no_live_implied = live_edge(
        leg, verdict, outs, midday_prob)
    row["live_implied_pct"] = (
        round(live_implied, 1) if live_implied is not None else None)
    row["live_edge"] = (
        round(edge_live, 1) if isinstance(edge_live, (int, float)) else None)
    row["gate_pass_live"] = (
        edge_live >= VALUE_GATE_THRESHOLD
        if isinstance(edge_live, (int, float)) else None)
    if no_live_implied:
        row.update({"status": "no_live_implied",
                    "bind": "no_2h_1x2", "action": "pending"})
    elif row["news_invalidates"]:
        row.update({"status": "news_invalidates", "action": "DROP"})
    elif row["gate_pass_booking"] is True and row["gate_pass_live"] is False:
        # Information-only drops (14 Dec 2026): price-only edge loss
        # flags, never drops. DROP above is news/market-gone only.
        row.update({"status": "edge_below_gate_live",
                    "action": "FLAG_ONLY"})
    elif row["move_flag_15pct"] and row["gate_pass_live"] is not False:
        row.update({"status": "price_moved_over_15pct", "action": "FLAG_ONLY"})
    elif row["gate_pass_booking"] is False or row["gate_pass_booking"] is None:
        row.update({"status": "booked_below_gate", "action": "no_action"})
    else:
        row.update({"status": "pass", "action": "no_action"})
    return row


def collect_legs(slips):
    """Unique booked legs across slips (first occurrence wins for
    static fields); slip names accumulate."""
    legs = {}
    for s in (slips or {}).get("slips") or []:
        for leg in s.get("legs") or []:
            key = (leg.get("eventId"), leg.get("market"), leg.get("outcome"),
                   norm_spec(leg.get("specifier")))
            rec = legs.setdefault(key, {
                "eventId": leg.get("eventId"),
                "match": "%s v %s" % (leg.get("home"), leg.get("away")),
                "league": leg.get("league"),
                "kickoff_wat": leg.get("kickoff_wat"),
                "market": leg.get("market"),
                "market_id": str(leg.get("market_id")) if leg.get("market_id") is not None else None,
                "outcome": leg.get("outcome"),
                "specifier": norm_spec(leg.get("specifier")),
                "analysed_odds": leg.get("odds"),
                "confidence": leg.get("confidence"),
                "raw_prob": leg.get("raw_prob"),
                "raw_edge": leg.get("raw_edge"),
                "slips": [],
            })
            if s.get("name") not in rec["slips"]:
                rec["slips"].append(s.get("name"))
    return legs


def gate_board(slips, verdicts, live_events, news_by_id=None,
               morning_prob_fn=None, midday_prob_fn=None, now=None,
               date_label=None):
    """Gate a whole board. morning_prob_fn / midday_prob_fn map an
    eventId to that event's S4 probability map (default: no probs, so
    non-pick legs without a raw_edge stay unknown). Returns
    (gate_dict, flags_dict)."""
    now = now or datetime.now(WAT)
    news_by_id = news_by_id or {}
    verdict_by_id = {}
    for v in (verdicts or {}).get("verdicts") or []:
        verdict_by_id.setdefault(v.get("eventId"), v)
    rows = []
    for _key, leg in collect_legs(slips).items():
        rows.append(gate_leg(
            leg,
            verdict_by_id.get(leg["eventId"]) or {},
            (live_events or {}).get(leg["eventId"]),
            bool((news_by_id.get(leg["eventId"]) or {}).get("invalidates")),
            morning_prob_fn(leg["eventId"]) if morning_prob_fn else {},
            midday_prob_fn(leg["eventId"]) if midday_prob_fn else {},
            now,
        ))
    assert_information_only_drops(rows)
    drop = [r for r in rows if r["action"] == "DROP"]
    flag = [r for r in rows if r["action"] == "FLAG_ONLY"]
    below = [r for r in rows if r["status"] == "booked_below_gate"]
    kicked = [r for r in rows if r["status"] == "kicked_off_no_live_odds"]
    pending = [r for r in rows
               if r["status"] in ("no_live_odds_yet", "no_live_implied")]
    gate = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z"),
        "gate": ("information-only drops: DROP only when team news "
                 "invalidates or the market is no longer offered; "
                 "price-only (live edge < +%.1f, move <= %.1f%%) is "
                 "FLAG_ONLY, never DROP" % (VALUE_GATE_THRESHOLD,
                                             MOVE_FLAG_PCT)),
        "board": ("delivered %s board: run-root verdicts.json/slips.json"
                  % (date_label or "today")),
        "live_odds_source": ("midday/odds/midday_odds.json (%d events)"
                             % len(live_events or {})),
        "summary": {
            "unique_booked_legs": len(rows),
            "gated_with_live_odds": len([r for r in rows if r["live_odds"] is not None]),
            "drop": len(drop), "flag_only": len(flag),
            "booked_below_gate": len(below),
            "kicked_off_no_live_odds": len(kicked),
            "no_live_odds_yet_pending": len(pending),
        },
        "legs": rows,
    }
    flags = {
        "generated_at_utc": gate["generated_at_utc"],
        "note": ("Midday flags (information-only drops: DROP only on "
                 "news invalidation or market no longer offered; "
                 "price-only edge loss below +%.1f flags only)."
                 % (VALUE_GATE_THRESHOLD,)),
        "drop_booked": drop,
        "flag_only_booked": flag,
        "drop_recoverable_recommend": [],
        "booked_below_gate": below,
        "kicked_off_no_live_odds": kicked,
        "no_live_odds_yet_pending": pending,
    }
    return gate, flags


def _load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def main(argv=None):
    """CLI: gate the delivered board in a run folder.

    python3 midday_value_gate.py --run-dir <run folder>
    Reads slips.json, verdicts.json, midday/odds/midday_odds.json,
    midday/news/team_news.json (if present), the morning S4 raw odds
    (raw/odds/<digits>.json) and midday S4 raws
    (midday/raw/s4_<digits>.json). Writes midday/value_gate.json and
    midday/midday_flags.json. Prints the one-line summary plus DROP /
    FLAG lines, as the dated copies did.
    """
    ap = argparse.ArgumentParser(
        description="Canonical midday value gate (F-232).")
    ap.add_argument("--run-dir", default=".",
                    help="Run folder holding slips.json / verdicts.json "
                         "(default: current directory).")
    ap.add_argument("--date", default=None,
                    help="Date label for the board string "
                         "(default: run folder basename).")
    args = ap.parse_args(argv)
    run = args.run_dir
    mid = os.path.join(run, "midday")
    date_label = args.date or os.path.basename(os.path.abspath(run))
    now = datetime.now(WAT)

    slips = _load_json(os.path.join(run, "slips.json"), {"slips": []})
    verdicts = _load_json(os.path.join(run, "verdicts.json"), {"verdicts": []})
    midday_odds = _load_json(os.path.join(mid, "odds", "midday_odds.json"))
    live_events = (midday_odds or {}).get("events") or {}
    team_news = _load_json(os.path.join(mid, "news", "team_news.json"))
    news_by_id = {e.get("eventId"): e
                  for e in (team_news or {}).get("fixtures") or []
                  if isinstance(e, dict) and e.get("eventId")}

    _morning, _midday = {}, {}

    def morning_probs(event_id):
        digits = (event_id or "").replace("sr:match:", "")
        if digits not in _morning:
            _morning[digits] = s4_prob_map(
                os.path.join(run, "raw", "odds", digits + ".json"))
        return _morning[digits]

    def midday_probs(event_id):
        digits = (event_id or "").replace("sr:match:", "")
        if digits not in _midday:
            _midday[digits] = s4_prob_map(
                os.path.join(mid, "raw", "s4_" + digits + ".json"))
        return _midday[digits]

    gate, flags = gate_board(
        slips, verdicts, live_events, news_by_id,
        morning_prob_fn=morning_probs, midday_prob_fn=midday_probs,
        now=now, date_label=date_label)
    with open(os.path.join(mid, "value_gate.json"), "w") as fh:
        json.dump(gate, fh, indent=1)
    with open(os.path.join(mid, "midday_flags.json"), "w") as fh:
        json.dump(flags, fh, indent=1)
    s = gate["summary"]
    print(f"legs={s['unique_booked_legs']} gated={s['gated_with_live_odds']} "
          f"drop={s['drop']} flag={s['flag_only']} "
          f"below_gate={s['booked_below_gate']} "
          f"kicked_off={s['kicked_off_no_live_odds']} "
          f"pending={s['no_live_odds_yet_pending']}")
    for r in flags["drop_booked"]:
        print(f"  DROP {r['match']} | {r['market']} {r['outcome']} | "
              f"booking_edge={r['booking_edge']} live_edge={r['live_edge']} "
              f"move={r['move_pct']}% slips={r['slips']}")
    for r in flags["flag_only_booked"]:
        print(f"  FLAG {r['match']} | {r['market']} {r['outcome']} | "
              f"live_edge={r['live_edge']} move={r['move_pct']}% slips={r['slips']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
