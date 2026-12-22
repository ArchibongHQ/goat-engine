#!/usr/bin/env python3
"""D-17 regression tests: non-senior classification + NONSENIOR slip.

- Routing: junior / reserve / youth / women's-club fixtures are NOT
  senior-eligible; women's senior internationals are eligible only
  with Data >= 40; unknown Data fails closed to NONSENIOR.
- Parity: the three classifier copies (story_selector,
  slip_builder, merge_early) agree on every fixture in the table.
- End-to-end: a non-senior leg lands on the NONSENIOR slip and on no
  main slip; a senior leg never lands on NONSENIOR; an early-pass
  non-senior leg lands on no main-board slip at all (the early pass
  books it on its own NONSENIOR slip at 22:00, never re-booked here).
- Cap: NONSENIOR takes the top 40 by combined score, never more;
  overflow legs stay selections on the board (the slip is a top-40
  subset, like every other top_n slip).
- Tier 1: a women's-club fixture passes the competition gate but is
  still blocked from three_odds by the routing check.

Run (targeted):  python3 -m unittest tests.test_nonsenior_slip -v
from the pipeline files dir. The full suite runs via tests/run_tests.py.
"""
import importlib.util
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARENT = STAGE
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector", os.path.join(PARENT, "story_selector.py"))
me = _load("merge_early", os.path.join(PARENT, "merge_early.py"))


# ---------------------------------------------------------------- helpers

def make_verdict(i, league="Synthetic League", home=None, away=None,
                 data=70, market="Over/Under", outcome="Over 1.5",
                 odds=1.30, raw_prob=70.0, combined=60.0, edge=5.0,
                 early=False, kickoff="12:00"):
    """One synthetic supported, eligible verdict.

    Mirrors tests.test_slip_structure.make_verdict, with league /
    team-name / data-score knobs for the D-17 routing. The verdict's
    own ``level`` field stays "Senior": it does not distinguish
    reserve / youth (F-227), so the classifier must re-derive the
    class from names.
    """
    gv = {
        "action": "KEEP",
        "agreement": {"agree": True, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        # Exact-leg audit stamp (Q4/Q17): the release gate fails
        # closed without a fresh SUPPORTED audit on this market,
        # specifier, outcome and price.
        "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": raw_prob,
                           "audited_market": market,
                           "audited_specifier": "total=1.5",
                           "audited_outcome": outcome,
                           "audited_odds": odds},
        "reason": "no strong disagreement",
        "swap": None,
    }
    return {
        "eventId": f"sr:match:900000{i:02d}",
        "home": home or f"Home {i}", "away": away or f"Away {i}",
        "league": league, "level": "Senior",
        "kickoff_wat": f"2026-12-02 {kickoff}:00+01:00",
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "odds": odds, "raw_prob": raw_prob, "combined_score": combined,
        "confidence": 92, "c_hat": 92.0, "lb_ev": 0.05, "implied_prob": 100.0 / odds,
        "ev_value": round(92.0 * odds - 100.0, 1), # ev_value stamp: clean gate needs point EV > 0 (16 Dec soften)
        "score_breakdown": {"edge": edge, "confidence": 65, "data": data,
                            "lowvar": 85, "news": 70, "total": combined},
        # Probability truth consistent with confidence and odds,
        # so the quarantine check judges routing, not arithmetic.
        "value_edge": round(92.0 - 100.0 / odds, 2),
        "odds_age_hours": 1.0,
        "thin_data": False, "early_pass_done": early,
        "pivoted": False, "specifier": "total=1.5",
        "goal_verifier": gv,
    }


def over15_line(odds=1.30, combined=60.0, raw_prob=95.0, **overrides):
    line = {"market": "Over/Under", "market_id": "18",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": odds, "raw_prob": raw_prob,
            "combined_score": combined, "confidence": 92, "implied_prob": 100.0 / odds,
            "value_edge": 5.0, "raw_edge": 5.0,
            "score_breakdown": {"edge": 25, "confidence": 70, "data": 70,
                                "lowvar": 85, "news": 70, "total": combined}}
    line.update(overrides)
    return line


def totals_reason(o15=None, o25=None):
    parts = []
    if o15 is not None:
        parts.append(f"Over 1.5 @{o15[0]} P {o15[1]}% imp {o15[2]}%")
    if o25 is not None:
        parts.append(f"Over 2.5 @{o25[0]} P {o25[1]}% imp {o25[2]}%")
    return "Priced: " + "; ".join(parts) + "."


def w_fixture(i, edge=5.0, o15_odds=1.30, o15_p=70.0, o15_imp=65.0,
              o25_odds=2.00, o25_p=50.0, combined=60.0, **kw):
    """A fixture in the W pool (Tier 1): totals reason prices Over 2.5
    with the given edge and Over 1.5, book offers FT Over 1.5 at
    o15_odds (strict market id 18). Returns (verdict, event)."""
    o25_imp = round(o25_p - edge, 1)
    v = make_verdict(i, combined=combined, **kw)
    v["evaluated_families"] = {
        "totals": {"reason": totals_reason(
                       o15=(o15_odds, o15_p, o15_imp),
                       o25=(o25_odds, o25_p, o25_imp)),
                   "combined_score": combined, "selected": False}}
    ev = {"eventId": v["eventId"], "home": v["home"], "away": v["away"],
          "odds": {"markets": [{"id": "18", "name": "Over/Under",
                                "outcomes": {"Over 1.5": o15_odds,
                                             "Under 1.5": 3.50}}]}}
    return v, ev


# (league, home, away, data_100, expected class, expected senior-eligible)
PARITY_FIXTURES = [
    ("Premier League", "Arsenal", "Chelsea", 70, "senior", True),
    ("Premier League U21", "Arsenal", "Chelsea", 70, "development", False),
    ("Premier League", "Arsenal U21", "Chelsea", 70, "development", False),
    ("Premier League Cup", "Arsenal U21", "Chelsea", 70, "development", False),
    ("Premier League", "Boca Juniors", "River Plate", 70, "senior", True),
    ("Liga MX, Women", "Tigres", "America", 70, "women_club", False),
    ("FIFA World Cup, Women", "Nigeria", "Brazil", 70, "women_senior", True),
    ("FIFA World Cup, Women", "Nigeria", "Brazil", 40, "women_senior", True),
    ("FIFA World Cup, Women", "Nigeria", "Brazil", 30, "women_senior", False),
    ("FIFA World Cup, Women", "Nigeria", "Brazil", None, "women_senior", False),
    ("U23 Pro League", "Anderlecht", "Gent", 70, "development", False),
    ("Reserve League", "Liverpool", "Everton", 70, "development", False),
    ("Youth League", "Ajax", "PSV", 70, "development", False),
    ("Academy Cup", "Man City", "Leeds", 70, "development", False),
    ("Championship", "Leeds", "Norwich", 70, "senior", True),
]


def _verdict_for_row(league, home, away, data):
    v = make_verdict(1, league=league, home=home, away=away,
                     data=data if data is not None else 70)
    if data is None:
        v["score_breakdown"] = {"edge": 5.0, "confidence": 65,
                                "lowvar": 85, "news": 70, "total": 60.0}
        v.pop("data_100", None)
    return v


class TestRouting(unittest.TestCase):
    def test_parity_table(self):
        for league, home, away, data, cls, elig in PARITY_FIXTURES:
            with self.subTest(league=league, home=home, data=data):
                v = _verdict_for_row(league, home, away, data)
                self.assertEqual(slip_builder.classify_nonsenior(v)[0], cls)
                ok, _cls, _why = slip_builder.senior_eligible(v)
                self.assertEqual(ok, elig)

    def test_boca_juniors_is_senior(self):
        # F-227: "junior" inside "Juniors" must not match.
        v = make_verdict(1, league="Primera LPF",
                         home="Rosario Central", away="Boca Juniors")
        self.assertEqual(slip_builder.classify_nonsenior(v)[0], "senior")
        self.assertTrue(slip_builder.senior_eligible(v)[0])

    def test_unknown_data_fails_closed(self):
        v = make_verdict(1, league="FIFA World Cup, Women",
                         home="Nigeria", away="Brazil")
        v["score_breakdown"] = {"edge": 5.0, "confidence": 65,
                                "lowvar": 85, "news": 70, "total": 60.0}
        ok, _cls, why = slip_builder.senior_eligible(v)
        self.assertFalse(ok)
        self.assertIn("unknown", why)


class TestClassifierParity(unittest.TestCase):
    """All three copies agree on every fixture in the table."""

    def test_story_selector_agrees(self):
        for league, home, away, data, cls, elig in PARITY_FIXTURES:
            with self.subTest(league=league, home=home, data=data):
                event = {"eventId": "sr:match:90000001", "league": league,
                         "home": home, "away": away}
                got = ss.classify_fixture(event)["class"]
                self.assertEqual(got, cls)
                routing = ss.slip_routing(ss.classify_fixture(event), data)
                self.assertEqual(routing["senior_eligible"], elig)

    def test_merge_early_agrees(self):
        for league, home, away, data, cls, elig in PARITY_FIXTURES:
            with self.subTest(league=league, home=home, data=data):
                v = _verdict_for_row(league, home, away, data)
                self.assertEqual(me.classify_nonsenior(v)[0], cls)
                ok, _cls, _why = me.senior_eligible(v)
                self.assertEqual(ok, elig)


class TestNonseniorSlip(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_nonsenior_legs_land_on_nonsenior_only(self):
        vs = [
            make_verdict(1, league="Premier League", combined=90.0),
            make_verdict(2, league="Premier League U21", combined=89.0),
            make_verdict(3, league="Liga MX, Women", combined=88.0),
            make_verdict(4, league="FIFA World Cup, Women", data=70,
                         combined=87.0),
            make_verdict(5, league="FIFA World Cup, Women", data=30,
                         combined=86.0),
            make_verdict(6, league="Reserve League", combined=85.0),
        ]
        out = slip_builder.build_slips(vs, None, self.cfg)
        ns_ids = {v["eventId"] for v in out["nonsenior"]["legs"]}
        self.assertEqual(ns_ids, {"sr:match:90000002", "sr:match:90000003",
                                  "sr:match:90000005", "sr:match:90000006"})
        # Ranked by combined score, best first.
        self.assertEqual([v["eventId"] for v in out["nonsenior"]["legs"]],
                         ["sr:match:90000002", "sr:match:90000003",
                          "sr:match:90000005", "sr:match:90000006"])
        # No main slip holds a non-senior leg.
        for name, slip in out.items():
            if name in ("nonsenior", "overnight"):
                continue
            ids = {v["eventId"] for v in slip["legs"]}
            self.assertFalse(ids & ns_ids, name)
        # The senior legs are on main slips, never on NONSENIOR.
        self.assertNotIn("sr:match:90000001", ns_ids)
        self.assertNotIn("sr:match:90000004", ns_ids)
        main_ids = set()
        for name, slip in out.items():
            if name == "nonsenior":
                continue
            main_ids |= {v["eventId"] for v in slip["legs"]}
        self.assertIn("sr:match:90000001", main_ids)
        self.assertIn("sr:match:90000004", main_ids)

    def test_nonsenior_cap_is_40_never_a_quota(self):
        vs = [make_verdict(i, league="Premier League U21",
                           combined=100.0 - i) for i in range(1, 46)]
        out = slip_builder.build_slips(vs, None, self.cfg)
        legs = out["nonsenior"]["legs"]
        self.assertEqual(len(legs), 40)
        self.assertEqual([v["eventId"] for v in legs],
                         [f"sr:match:900000{i:02d}" for i in range(1, 41)])
        # The 5 overflow legs are still selections on the board — the
        # slip is a top-40 subset, like every other top_n slip.
        self.assertEqual(len(vs), 45)
        self.assertTrue(all(v["verdict"] == "SELECTION" for v in vs))

    def test_early_pass_legs_never_leak_into_main_slips(self):
        vs = [
            make_verdict(1, league="Premier League", early=True,
                         kickoff="02:00", combined=90.0),
            make_verdict(2, league="Premier League U21", early=True,
                         kickoff="02:00", combined=89.0),
            make_verdict(3, league="Premier League", combined=88.0),
        ]
        out = slip_builder.build_slips(vs, None, self.cfg)
        # Overnight is exempt from senior routing (11 Dec 2026):
        # early legs, senior or not, belong to Overnight only.
        self.assertEqual([v["eventId"] for v in out["overnight"]["legs"]],
                         ["sr:match:90000001", "sr:match:90000002"])
        for name, slip in out.items():
            if name == "overnight":
                continue
            ids = {v["eventId"] for v in slip["legs"]}
            self.assertNotIn("sr:match:90000002", ids, name)
            self.assertNotIn("sr:match:90000001", ids, name)
        # The main-run senior leg is on main slips, never on overnight.
        self.assertNotIn("sr:match:90000003",
                         {v["eventId"] for v in out["overnight"]["legs"]})

    def test_long_and_lottery_inherit_senior_only(self):
        # A non-senior leg that tops the lottery pool must not reach
        # the Long bands or Lottery through it (strategy slips).
        vs = [
            make_verdict(1, league="Premier League U21", combined=99.0),
            make_verdict(2, league="Premier League", combined=60.0),
            make_verdict(3, league="Premier League", combined=59.0),
            make_verdict(4, league="Premier League", combined=58.0),
        ]
        out = slip_builder.build_slips(vs, None, self.cfg)
        for name in ("long_50", "long_100", "lottery_ticket",
                     "steady_2"):
            ids = {v["eventId"] for v in out[name]["legs"]}
            self.assertNotIn("sr:match:90000001", ids, name)
        self.assertIn("sr:match:90000001",
                      {v["eventId"] for v in out["nonsenior"]["legs"]})

    def test_routing_blocks_womens_club_but_not_senior(self):
        # Liga MX, Women passes the competition gate (women's senior
        # leagues are not excluded by name alone); routing keeps it
        # off every main slip, Steady 2 included.
        def board(league):
            fixtures = []
            # Thirty six fixtures, not three: coverage first overlap
            # priority (21 Dec 2026) spends the first fixture
            # appearances on long and bold slips, and Steady 2
            # must refill from legs still under the cap. The
            # routing assertions below are unchanged in kind.
            for i in range(36):
                edge, combined = 12.0 - i * 0.1, 99.0 - i
                # Over 1.5 at 1.50 clears the clean-slip lb_ev
                # gate, so this proves routing, not the lb_ev trim.
                v, ev = w_fixture(i + 1, edge=edge, combined=combined,
                                  league=league, o15_odds=1.50,
                                  o15_imp=66.7)
                fixtures.append((v, ev))
            vs = [v for v, _ in fixtures]
            evs = [e for _, e in fixtures]
            return slip_builder.build_slips(vs, None, self.cfg, events=evs)

        women = board("Liga MX, Women")
        self.assertEqual(women["steady_2"]["legs"], [])
        self.assertEqual(
            {k: len(v["legs"]) for k, v in women.items()
             if v["legs"]}, {"nonsenior": 36})
        senior = board("Premier League")
        # Steady 2 is exact 2 since the 18 Dec 2026 audit.
        self.assertEqual(len(senior["steady_2"]["legs"]), 2)
        self.assertEqual(senior["nonsenior"]["legs"], [])


class TestEarlyPassSplit(unittest.TestCase):
    def test_split_nonsenior(self):
        vs = [
            make_verdict(1, league="Premier League"),
            make_verdict(2, league="Premier League U21"),
            make_verdict(3, league="Liga MX, Women"),
            make_verdict(4, league="FIFA World Cup, Women", data=70),
        ]
        senior, nonsenior = me.split_nonsenior(vs)
        self.assertEqual([v["eventId"] for v in senior],
                         ["sr:match:90000001", "sr:match:90000004"])
        self.assertEqual([v["eventId"] for v in nonsenior],
                         ["sr:match:90000002", "sr:match:90000003"])

    def test_merge_early_leg_shape(self):
        # leg() (the early-pass leg builder) carries the fields the
        # split needs; a non-senior early leg is routable from it.
        v = make_verdict(2, league="Premier League U21", early=True,
                         kickoff="02:00")
        v["bookAs"] = {"market_name": "Over/Under",
                       "specifier": "total=1.5",
                       "selection_desc": "Over 1.5"}
        self.assertFalse(me.senior_eligible(v)[0])


class TestConfig(unittest.TestCase):
    def test_nonsenior_is_twenty_sixth_of_twenty_seven_approved_slips(self):
        # Test-change-reason: strategy slips (17 Dec 2026) made it
        # 16 approved slips; audit 18 Dec 2026 adds EV+ Six,
        # Verified Three and Plus-Line Away Five, and three_odds
        # was restored first and PR #719 added enhanced second,
        # so 21 in total. The approved P categories (19 Dec 2026)
        # add single_pick, the three Slip Score slips,
        # non_under_three and singles_basket before ev_plus_six,
        # so 27 in total, nonsenior 26th, overnight last.
        cfg = slip_builder.load_config(CONFIG)
        self.assertEqual(len(cfg["approved_slips"]), 27)
        self.assertEqual(cfg["approved_slips"][0], "three_odds")
        self.assertEqual(cfg["approved_slips"].index("nonsenior"), 25)
        self.assertIn("nonsenior", cfg["approved_slips"])
        self.assertEqual(cfg["global"]["board_order"][-2], "nonsenior")
        self.assertIn("nonsenior", cfg["global"]["build_order"])
        cat = next(c for c in cfg["categories"]
                   if c["name"] == "nonsenior")
        self.assertEqual(cat["tier"], 6)
        self.assertEqual(cat["build"]["n"], 40)
        self.assertEqual(cat["max_legs"], 40)
        self.assertNotIn("quota", cat["build"])


if __name__ == "__main__":
    unittest.main()
