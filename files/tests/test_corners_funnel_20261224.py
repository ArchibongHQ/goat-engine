"""Corners funnel fix, 24 Dec 2026.

Fail-before evidence (probe: corners-funnel-probe-20261224.md): the
Borneo Samarinda v Arema FC away corners Over 2.5 line priced at raw
68.8 percent against implied 68.1 percent (raw edge +0.7 points,
expected value about -6.4 percent, value edge -9.1 after the corner
and low-line discounts) recorded in_set false, so no best line was
recorded, the family pool saw zero candidates, and the supported-only
corners fence would have blocked the leg anyway. The inventory
widening guard never probed a no-corners fixture below a 250-market
listing, so thin catalogue was recorded as a finding, not a guess.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import corners_pricing as cp
import inventory_widening as iw
import slip_builder as sb

CFG = sb.load_config(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "slips_config.json"))


def _ngr(hf, ha, af, aa, n=5):
    def side(f, a):
        return {"matches_with_data": n,
                "per_match": [{"corners_for": f, "corners_against": a}
                              for _ in range(n)]}
    return {"home": side(hf, ha), "away": side(af, aa)}


# ---------------------------------------------------------------- item 1
def test_borneo_shape_raw_edge_judged_before_discounts():
    # Exact Borneo numbers: raw edge +0.7, EV -6.4, value edge -9.1.
    assert cp.selectable(
        rates_verified=True, distance_ok=True, raw_prob_pct=68.8,
        raw_edge_pts=0.7, ev_pts=-6.4) is True
    # Verified rates and the distance rule still gate selectability.
    assert cp.selectable(
        rates_verified=False, distance_ok=True, raw_prob_pct=68.8,
        raw_edge_pts=0.7, ev_pts=-6.4) is False
    assert cp.selectable(
        rates_verified=True, distance_ok=False, raw_prob_pct=68.8,
        raw_edge_pts=0.7, ev_pts=-6.4) is False
    # A negative raw edge is still not selectable, and the winner's
    # curse cap still applies, now on the raw edge.
    assert cp.selectable(
        rates_verified=True, distance_ok=True, raw_prob_pct=68.8,
        raw_edge_pts=-0.5, ev_pts=-8.0) is False
    assert cp.selectable(
        rates_verified=True, distance_ok=True, raw_prob_pct=68.8,
        raw_edge_pts=20.0, ev_pts=10.0) is False
    # The 40 percent floor is judged on the raw probability, before
    # the corner and low-line discounts.
    assert cp.selectable(
        rates_verified=True, distance_ok=True, raw_prob_pct=39.9,
        raw_edge_pts=0.7, ev_pts=-6.4) is False


def test_priced_line_positive_raw_negative_value_edge_is_in_set():
    markets = {
        "Corners - Over/Under": {"Over 8.5": 1.40, "Under 8.5": 2.90,
                                 "Over 6.5": 1.12, "Under 6.5": 5.50},
        "Home Team Total Corners": {"Over 3.5": 1.30, "Under 3.5": 3.30},
        "Away Team Total Corners": {"Over 3.5": 1.50, "Under 3.5": 2.50},
    }
    cands = cp.price_corners(markets, _ngr(6, 4, 5, 6))
    total65 = [c for c in cands if c["label"] == "Total Corners Over 6.5"]
    assert len(total65) == 1
    c = total65[0]
    # The discount stack still shows in the recorded value edge and
    # confidence, for ranking and labels. It no longer fences in_set.
    assert c["edge"] > 0
    assert c["calibrated_edge"] < 0
    assert c["in_set"] is True
    assert c["ev_pts"] < 0  # point EV recorded honestly, not hidden
    assert c["in_set_basis"] == "raw_edge_pre_discount"


# ---------------------------------------------------------------- item 2/3
BORNEO_LINE = {
    "market": "Away Team Total Corners", "outcome": "Over 2.5",
    "specifier": "total=2.5", "market_id": "999", "odds": 1.36,
    "raw_prob": 68.8, "implied_prob": 68.1, "value_edge": -9.1,
    "raw_edge": 0.7, "confidence": 59.0, "combined_score": 40.0,
    "in_set": False,
}


def _verdict(audit="WEAKLY_SUPPORTED", with_lambda=True, priced=True):
    reason = ("Corner lambdas H 5.3 / A 3.6 / total 8.9 (last-5, n=5, "
              "shrunk to league mean 4.75/team)."
              if with_lambda else "no lambda recorded")
    corners = {"best_line": None, "reason": reason}
    if priced:
        corners["priced_lines"] = [dict(BORNEO_LINE)]
    return {
        "eventId": "sr:match:73576806", "home": "Borneo Samarinda",
        "away": "Arema FC", "league": "Super League", "level": "senior",
        "kickoff_wat": "2026-12-24 20:00", "verdict": "SELECTION",
        "market": "Over/Under", "outcome": "Over 1.5",
        "specifier": "total=1.5", "market_id": "18", "odds": 1.5,
        "raw_prob": 70.0, "confidence": 65.0, "value_edge": 3.0,
        "implied_prob": 66.7, "combined_score": 55.0,
        "thin_data": False,
        "goal_verifier": {"evidence_audit": {"verdict": audit}},
        "evaluated_families": {"corners": corners},
    }


def _corners_cat():
    return [c for c in CFG["categories"] if c["name"] == "corners_10"][0]


def test_priced_corners_leg_visible_to_family_pool_with_labels():
    v = _verdict()
    pool, counts = sb._family_candidates(_corners_cat(), [v], [v], CFG)
    assert counts["priced_line_candidates"] == 1
    assert len(pool) == 1
    leg = pool[0]
    assert leg["market"] == "Away Team Total Corners"
    assert leg["outcome"] == "Over 2.5"
    assert leg["corners_in_set_state"] == "not_in_set"
    assert "corners_priced_not_in_set" in leg["gate_labels"]
    assert leg["ranking_penalty_pts"] >= 25.0
    # Clean floor unchanged: the leg passes it on its recorded
    # lower-bound expected value, it is not waved through.
    assert leg["lb_ev"] >= -0.218


def test_best_line_with_negative_value_edge_still_enters_pool():
    v = _verdict(priced=False)
    v["evaluated_families"]["corners"]["best_line"] = dict(
        BORNEO_LINE, in_set=True)
    pool, counts = sb._family_candidates(_corners_cat(), [v], [v], CFG)
    assert counts["best_line_candidates"] == 1
    assert len(pool) == 1
    assert pool[0]["corners_in_set_state"] == "in_set"


def test_corners_audit_and_lambda_are_labels_not_fences():
    # Weak audit on the fixture pick no longer blocks a corners leg.
    v = _verdict(audit="WEAKLY_SUPPORTED")
    leg = sb._family_synthetic_leg(v, "corners", dict(BORNEO_LINE))
    ok, reasons = sb.slip_admission(leg, CFG, "corners_10", verdict=v)
    assert ok, reasons
    assert "corners_audit_not_supported" not in reasons
    assert any(lbl.startswith("corners_audit_")
               for lbl in leg["gate_labels"])
    # An unsourced lambda record labels and penalty-ranks the leg.
    # It does not block it: the priced leg itself is the evidence a
    # lambda existed upstream, the missing stamp is a record gap.
    v2 = _verdict(with_lambda=False)
    leg2 = sb._family_synthetic_leg(v2, "corners", dict(BORNEO_LINE))
    ok2, reasons2 = sb.slip_admission(leg2, CFG, "corners_10", verdict=v2)
    assert ok2, reasons2
    assert "corners_lambda_unsourced" in leg2["gate_labels"]
    # NOT_SUPPORTED still blocks every slip, corners included.
    v3 = _verdict(audit="NOT_SUPPORTED")
    leg3 = sb._family_synthetic_leg(v3, "corners", dict(BORNEO_LINE))
    ok3, reasons3 = sb.slip_admission(leg3, CFG, "corners_10", verdict=v3)
    assert not ok3 and "audit_not_supported" in reasons3


def test_priced_under_corners_leg_never_enters_pool():
    v = _verdict()
    under = dict(BORNEO_LINE, outcome="Under 2.5")
    v["evaluated_families"]["corners"]["priced_lines"] = [under]
    pool, counts = sb._family_candidates(_corners_cat(), [v], [v], CFG)
    assert pool == []
    assert counts["priced_line_candidates"] == 0


# ---------------------------------------------------------------- item 4
def _ev(eid, listing, n_markets, corners=False, stats=False):
    markets = [{"id": str(i), "name": "1X2", "desc": "",
                "group": "Main", "outcomes": {"1": 2.0}}
               for i in range(n_markets)]
    if corners:
        markets.append({"id": "c", "name": "Corners - Over/Under",
                        "desc": "", "group": "Corners",
                        "outcomes": {"Over 8.5": 1.9}})
    ev = {"eventId": eid, "home": "H", "away": "A", "league": "L",
          "marketCount_listing": listing,
          "odds": {"markets": markets, "market_count": len(markets)}}
    if stats:
        ev["stats"] = {"non_goal_rates": {"home": {"corners": {
            "corner_kicks": 5.1}}}}
    return ev


def test_no_corners_below_250_is_unconfirmed_not_a_finding():
    row = iw.classify_fixture(_ev("sr:match:1", 229, 219))
    assert row["status"] == "no_corners_unconfirmed"
    assert row["corners_offered"] is False


def test_largest_catalogue_no_corners_gets_capped_probe():
    events = [_ev("sr:match:%d" % i, 100 + i, 95 + i)
              for i in range(10)]
    events.append(_ev("sr:match:big", 229, 219))
    plan, deferred = iw.widening_plan(events, budget=80)
    probes = [p for p in plan if p["status"] == "corners_probe"]
    # One capped probe set: the largest catalogues first, never all
    # fifty-five, and the rest stay unconfirmed, not confirmed absent.
    assert 0 < len(probes) <= iw.CORNERS_PROBE_TOP_N
    assert probes[0]["eventId"] == "sr:match:big"
    # Unified probe width is top ten (data parity lane), so the
    # smallest probed listing here is 101, still largest first.
    assert all(p["listing_markets"] >= 101 for p in probes)
    assert [p["listing_markets"] for p in probes] == sorted(
        (p["listing_markets"] for p in probes), reverse=True)


def test_not_offered_confirmed_only_after_refetch():
    events = [_ev("sr:match:big", 229, 219, stats=True),
              _ev("sr:match:small", 84, 75)]
    fetched = {e["eventId"]: (list(e["odds"]["markets"]), "ok")
               for e in events}
    # Probe cap of one: only the largest catalogue is re-fetched.
    rep = iw.widen_events(events, pace_s=0, probe_budget=1,
                          fetcher=lambda eid: fetched[eid],
                          sleep=lambda s: None)
    outcomes = {r["eventId"]: r["outcome"] for r in rep["results"]}
    assert outcomes["sr:match:big"] == "not_offered_confirmed"
    assert events[0]["odds"]["corners_not_offered_confirmed"] is True
    # The small fixture was not probed, so nothing confirms absence.
    assert "corners_not_offered_confirmed" not in events[1]["odds"]
    assert rep["corners_probe"]["confirmed_not_offered"] == 1
    assert rep["corners_probe"]["probe_attempted"] == 1
    assert rep["corners_probe"]["unprobed_no_corners"] == 1


def test_coverage_prints_corner_stats_beside_market_coverage():
    events = [_ev("sr:match:1", 229, 219, stats=True),
              _ev("sr:match:2", 200, 190, corners=True, stats=True),
              _ev("sr:match:3", 84, 75)]
    rep = iw.coverage_report(events)
    assert rep["corners_offered_fixtures"] == 1
    assert rep["corners_stats_fixtures"] == 2
    rows = {r["eventId"]: r for r in rep["rows"]}
    assert rows["sr:match:1"]["corners_stats_present"] is True
    assert rows["sr:match:3"]["corners_stats_present"] is False


import unittest as _unittest
class _PlainFunctionTests(_unittest.TestCase):
    pass
def _register_plain_tests():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            setattr(_PlainFunctionTests, name,
                    lambda self, f=fn: f())
_register_plain_tests()
del _register_plain_tests
