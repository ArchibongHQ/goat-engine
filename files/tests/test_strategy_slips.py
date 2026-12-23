#!/usr/bin/env python3
"""Strategy slips (17 Dec 2026, Option C): 6 odds bands + 6 strategy
categories + Lottery, guardrails on every clean slip.

Run from files/: PYTHONPATH=.:tests python3 -m unittest \
    tests.test_strategy_slips -v
"""
import copy
import os
import sys
import unittest
from collections import Counter
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slip_builder  # noqa: E402
import leg_parity  # noqa: E402
import create_whatsapp_jobs  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")

STRATEGY_12 = ["steady_2", "steady_5", "bold_10", "bold_20", "long_50",
               "long_100", "goal_rush", "corners_10", "halves_10",
               "value_picks", "banker_treble", "clean_sheet"]
RETIRED_OLD = ["top_5", "hundred_odds", "thousand_odds",
               "twenty_thousand_odds", "defensible_10", "match_result_10"]

_MARKETS = [
    ("Over/Under", "Over 2.5", "totals"),
    ("GG/NG", "Yes", "btts"),
    ("1X2", "Home", "1x2"),
    ("Double Chance", "Home or Draw", "double_chance"),
    ("Home O/U", "Over 1.5", "team_totals"),
    ("Draw No Bet", "Home", "draw_no_bet"),
]


def line(market, market_id, outcome, odds=1.50, edge=8.0, specifier=""):
    # Probability truth consistent by construction (Q4/Q17):
    # confidence is implied plus the claimed edge, capped, and
    # the line carries its own exact-leg SUPPORTED audit and
    # odds age, so the release gate judges the strategy pool
    # mechanism, not stale synthetic arithmetic.
    conf = min(92.0, round(100.0 / odds + edge, 2))
    return {"market": market, "market_id": str(market_id),
            "specifier": specifier, "outcome": outcome, "odds": odds,
            "raw_prob": conf, "combined_score": 60.0,
            "confidence": conf, "c_hat": conf,
            "value_edge": round(conf - 100.0 / odds, 2),
            "raw_edge": round(conf - 100.0 / odds, 2),
            "ev_value": round(conf * odds - 100.0, 1),
            "odds_age_hours": 1.0,
            "goal_verifier": {"action": "KEEP", "trigger": "NONE",
                "evidence_audit": {"verdict": "SUPPORTED",
                    "audited_market": market,
                    "audited_specifier": specifier,
                    "audited_outcome": outcome,
                    "audited_odds": odds}},
            # De-vigged implied near confidence: a normal coherent
            # leg (Option A coherence quarantine, 17 Dec 2026).
            "implied_prob": round(100.0 / odds, 2),
            "score_breakdown": {"edge": 50.0 + edge, "confidence": 92,
                                "data": 70, "lowvar": 85, "news": 70,
                                "total": 60.0}}


def mk(i, edge=5.0, odds=1.50, conf=80.0, thin=False, lb_ev=0.05,
       market=None, outcome=None, family=None, families=None):
    m, o, fam = _MARKETS[i % len(_MARKETS)]
    market, outcome, family = market or m, outcome or o, family or fam
    return {
        "eventId": "sr:match:930000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-18 12:00:00+01:00",
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "market_family": family, "market_id": "18",
        "specifier": "total=2.5", "odds": odds, "raw_prob": conf,
        "combined_score": 60.0, "confidence": conf, "c_hat": conf,
        "ev_value": round(conf * odds - 100.0, 1), "lb_ev": lb_ev,
        "p_push": 0.0,
        # De-vigged implied near confidence: coherent normal leg.
        # value_edge derived from confidence and odds so the
        # quarantine check agrees with the claim (Q4/Q17).
        "implied_prob": round(100.0 / odds, 2),
        "value_edge": round(conf - 100.0 / odds, 2),
        "odds_age_hours": 1.0,
        "story_pick": {"market": market, "outcome": outcome},
        "story_disagrees": False,
        "score_breakdown": {"edge": 50.0 + edge, "confidence": conf,
                            "data": 70, "lowvar": 85, "news": 70,
                            "total": 60.0},
        "thin_data": thin, "early_pass_done": False, "pivoted": False,
        "bookAs": {"market_id": "18", "market_name": market,
                   "specifier": "total=2.5", "selection_desc": outcome},
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "agreement": {"agree": True, "distance_pts": 1.0,
                          "evidence": "synthetic", "story_pick": None},
            # Exact-leg audit stamp (Q4/Q17).
            "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                               "evidence": "synthetic", "flags": [],
                               "recomputed_prob": conf,
                               "audited_market": market,
                               "audited_specifier": "total=2.5",
                               "audited_outcome": outcome,
                               "audited_odds": odds},
            "reason": "NONE: synthetic", "swap": None,
            "swap_target_audit": None},
        "evaluated_families": families or {},
    }


def board(n=60):
    vs = []
    for i in range(n):
        fams = {
            "corners": {"best_line": line(
                "Corners - Over/Under", "900100", "Over 8.5",
                odds=1.60, edge=9.0 - i * 0.05, specifier="total=8.5")},
            "halves": {"best_line": line(
                "1st Half - Over/Under", "60", "Over 0.5",
                odds=1.45, edge=8.0 - i * 0.05, specifier="total=0.5")},
            "clean_sheet": {"best_line": line(
                "Home Team Clean Sheet", "104", "Yes",
                odds=1.90, edge=7.0 - i * 0.05)},
            "totals": {"best_line": line(
                "Over/Under", "18", "Over 2.5", odds=1.80,
                edge=8.5 - i * 0.05, specifier="total=2.5")},
        }
        vs.append(mk(i, edge=12.0 - i * 0.1, conf=88.0 - i * 0.3,
                     families=fams))
    return vs


def build(vs):
    cfg = slip_builder.load_config(CONFIG)
    with mock.patch.object(slip_builder, "_phase4_enabled",
                           return_value=True), \
            mock.patch.object(slip_builder, "_early_overnight_legs",
                              return_value=None):
        return slip_builder.build_slips(copy.deepcopy(vs), None, cfg)


class TestStrategyConfig(unittest.TestCase):
    def test_twelve_strategy_categories_plus_lottery(self):
        cfg = slip_builder.load_config(CONFIG)
        for name in STRATEGY_12 + ["lottery_ticket"]:
            self.assertIn(name, cfg["approved_slips"])
        for name in RETIRED_OLD:
            self.assertNotIn(name, cfg["approved_slips"])
            self.assertIn(name, cfg["retired"])
        self.assertEqual(cfg["global"]["board_order"],
                         cfg["approved_slips"])
        self.assertEqual([c["name"] for c in cfg["categories"]],
                         cfg["approved_slips"])
        for cat in cfg["categories"]:
            self.assertLessEqual(cat["max_legs"], 50)

    def test_band_definitions(self):
        cfg = slip_builder.load_config(CONFIG)
        cats = {c["name"]: c for c in cfg["categories"]}
        # Test-change-reason: Steady 2 is exactly 2 legs (18 Dec
        # 2026 audit), so min_legs and cap are both 2.
        want = {"steady_2": (2, 3, 2, 2), "steady_5": (5, 10, 5, 8),
                "bold_10": (10, 20, 8, 12), "bold_20": (20, 50, 10, 16),
                "long_50": (50, 100, 14, 20),
                "long_100": (100, None, 18, 30)}
        for name, (floor, ceiling, lo, hi) in want.items():
            b = cats[name]["build"]
            self.assertEqual((b["target"], b.get("ceiling"),
                              b["min_legs"], b["cap"]),
                             (floor, ceiling, lo, hi), name)
            self.assertTrue(b["exclude_thin_data"], name)

    def test_clean_categories_cover_strategy_set(self):
        for name in STRATEGY_12:
            self.assertIn(name, leg_parity.CLEAN_CATEGORIES)

    def test_option_c_label_and_kill_thresholds(self):
        # Peter approved Option C 17 Dec 2026: 12 categories plus the
        # user builder, deploy from that day board. The config must not
        # keep calling it Option B, and every shipped category carries
        # a trial window and kill threshold fed by the daily scorecard.
        cfg = slip_builder.load_config(CONFIG)
        self.assertIn("Option C", cfg["source"])
        self.assertNotIn("Option B", cfg["source"])
        cats = {c["name"]: c for c in cfg["categories"]}
        for name in STRATEGY_12 + ["lottery_ticket"]:
            self.assertNotIn("Option B", cats[name]["note"], name)
            trial = cats[name]["trial"]
            self.assertGreaterEqual(trial["scored_days"], 7, name)
            self.assertTrue(trial["kill_if"], name)
            self.assertIn("booked_slips", trial["feed"], name)
            self.assertIn("weekly review", trial["review"], name)
            # Thresholds are a draft until Peter sets the bar.
            # Test-change-reason: steady_2 is the approved P2
            # Double Pick (19 Dec 2026), so its trial is the
            # approved trial; the rest stay draft.
            self.assertEqual(trial["status"],
                             "approved-trial" if name == "steady_2"
                             else "draft-pending-owner-approval",
                             name)


class TestStrategyBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.built = build(board())

    def test_all_categories_built(self):
        for name in STRATEGY_12 + ["lottery_ticket"]:
            self.assertIn(name, self.built)

    def test_bands_land_in_band_with_leg_range(self):
        cfg = slip_builder.load_config(CONFIG)
        cats = {c["name"]: c for c in cfg["categories"]}
        for name in ("steady_2", "steady_5", "bold_10", "bold_20",
                     "long_50", "long_100"):
            slip = self.built[name]
            b = cats[name]["build"]
            self.assertLessEqual(len(slip["legs"]), b["cap"], name)
            if len(slip["legs"]) < b["min_legs"]:
                # Short of the leg range: renamed honest, with reason.
                self.assertIn("legs)", slip["display_name"], name)
                self.assertTrue(slip["shortfall"], name)
                if b.get("ceiling"):
                    self.assertLess(slip["combined_odds"],
                                    b["ceiling"], name)

    def test_overlap_cap_three_clean_slips(self):
        # Test-change-reason: Peter exempted the eight optional
        # categories from the overlap cap only on 23 Dec 2026
        # at 18:22 WAT. Halves 10, Value Picks and Clean Sheet
        # in this strategy set are optional, so the cap of
        # three binds the core strategy slips. Any leg above
        # three across the whole set must owe the excess to
        # those named optional slips alone.
        optional = {"halves_10", "value_picks", "clean_sheet"}
        core_counts = Counter()
        all_counts = Counter()
        optional_counts = Counter()
        for name in STRATEGY_12:
            for leg in self.built[name]["legs"]:
                # The cap unit is the fixture. Alternative
                # markets on one fixture count together, which
                # is stricter than counting exact legs.
                key = leg["eventId"]
                all_counts[key] += 1
                if name in optional:
                    optional_counts[key] += 1
                else:
                    core_counts[key] += 1
        self.assertTrue(core_counts)
        self.assertLessEqual(max(core_counts.values()), 3)
        for key, total in all_counts.items():
            if total > 3:
                self.assertLessEqual(
                    total - optional_counts[key], 3, key)

    def test_no_under_or_gg_no_anywhere(self):
        for name, slip in self.built.items():
            for leg in slip["legs"]:
                self.assertFalse(
                    slip_builder.is_under_direction(leg),
                    "%s %s %s" % (name, leg.get("market"),
                                  leg.get("outcome")))

    def test_banker_is_highest_confidence(self):
        # Coverage first overlap priority (21 Dec 2026) puts
        # Banker Treble near the end, so the highest confidence
        # legs may already sit on three clean slips. The banker
        # must still take the highest confidence legs that stay
        # under the overlap cap of three.
        legs = self.built["banker_treble"]["legs"]
        self.assertEqual(len(legs), 3)
        counts = Counter()
        for name in slip_builder.OVERLAP_PRIORITY:
            if name == "banker_treble":
                break
            info = self.built.get(name, {})
            # A slip deduped empty after the overlap cap still
            # spent its fixture appearances during the cap, when
            # it could have diverged. Its duplicate legs are the
            # record of those appearances.
            spent = info.get("legs") or info.get(
                "duplicate_legs") or []
            for leg in spent:
                counts[leg["eventId"]] += 1
        # Candidate universe: legs that reached a core clean slip.
        # Optional overlap-exempt slips can carry a synthetic
        # family leg for a fixture whose verdict leg is not a
        # banker candidate, so they do not prove candidacy.
        universe = set()
        for name, info in self.built.items():
            if name in slip_builder.OVERLAP_EXEMPT:
                continue
            universe.update(l["eventId"]
                            for l in info.get("legs", []))
        want = []
        for i in range(60):
            eid = "sr:match:930000%02d" % i
            if eid in universe and counts[eid] < 3:
                want.append(eid)
            if len(want) == 3:
                break
        # Test-change-reason: exact-duplicate dedup is approved
        # and Three Odds reserves first. When the three highest
        # confidence legs are exactly the Three Odds set, Banker
        # Treble cannot mint a second code for the same set. It
        # keeps the first two and takes the next highest
        # confidence core candidate under the cap instead.
        three = {l["eventId"]
                 for l in self.built["three_odds"]["legs"]}
        if set(want) == three:
            want = want[:2]
            for i in range(60):
                eid = "sr:match:930000%02d" % i
                if eid in universe and eid not in want \
                        and eid not in three and counts[eid] < 3:
                    want.append(eid)
                    break
        self.assertEqual([l["eventId"] for l in legs], want)

    def test_goal_rush_goals_only(self):
        for leg in self.built["goal_rush"]["legs"]:
            self.assertTrue(
                slip_builder.in_family(
                    leg, "goals",
                    slip_builder.load_config(CONFIG)), leg)

    def test_clean_sheet_family_only(self):
        legs = self.built["clean_sheet"]["legs"]
        self.assertTrue(legs)
        for leg in legs:
            self.assertIn("Clean Sheet", leg["market"])

    def test_max_fifty_legs(self):
        for name, slip in self.built.items():
            self.assertLessEqual(len(slip["legs"]), 50, name)


class TestGuardrails(unittest.TestCase):
    def test_thin_excluded_from_clean_kept_on_lottery(self):
        vs = board(20)
        for v in vs[:5]:
            v["thin_data"] = True
        built = build(vs)
        thin_ids = {v["eventId"] for v in vs[:5]}
        for name in STRATEGY_12:
            ids = {l["eventId"] for l in built[name]["legs"]}
            self.assertFalse(ids & thin_ids, name)

    def test_below_floor_excluded_from_clean(self):
        vs = board(20)
        for v in vs[:5]:
            v["lb_ev"] = -0.30
        built = build(vs)
        bad = {v["eventId"] for v in vs[:5]}
        for name in STRATEGY_12:
            # Every shipped clean leg passes the floor on its own
            # numbers. A family best-line leg is a different market
            # on the fixture and is judged on its own lb_ev, so the
            # fixture may still appear there.
            for leg in built[name]["legs"]:
                self.assertTrue(
                    leg_parity.clean_lb_ok(name, leg),
                    "%s %s lb_ev=%s" % (name, leg["eventId"],
                                        leg.get("lb_ev")))
            verdict_legs = {l["eventId"]
                            for l in built[name]["legs"]
                            if not l.get("sourced_from")}
            self.assertFalse(verdict_legs & bad, name)

    def test_ship_short_renamed_to_achieved(self):
        built = build(board(4))
        slip = built["corners_10"]
        if 0 < len(slip["legs"]) < 10:
            self.assertIn("%d legs" % len(slip["legs"]),
                          slip["display_name"])
        steady = built["steady_5"]
        if steady["combined_odds"] and steady["combined_odds"] < 5:
            self.assertIn("achieved", steady["display_name"])


class TestWhatsAppCounts(unittest.TestCase):
    def test_counts_use_analysed_verdicts_not_inventory(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            verdicts = [{"verdict": "SELECTION"}] * 74 + \
                [{"verdict": "NO_BET"}] * 9
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump({"verdicts": verdicts}, f)
            with open(os.path.join(d, "fixtures.json"), "w") as f:
                json.dump([{"eventId": str(i)} for i in range(87)], f)
            self.assertEqual(create_whatsapp_jobs.counts(d),
                             (83, 74, 9))


if __name__ == "__main__":
    unittest.main()
