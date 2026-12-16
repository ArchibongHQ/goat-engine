#!/usr/bin/env python3
"""Empty slip categories (11 Dec 2026 second board): Phase 5 eligibility
alignment, family best-line pools, 20,000-odds reach/distinctness,
non-senior routing and empty-reason plumbing.

Run from files/tests: python3 -m unittest test_empty_slip_categories -v
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402
import build_telegram_codes_message as telegram  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")


def line(market, market_id, outcome, odds=1.50, edge=8.0, specifier="",
         raw_prob=95.0):
    return {"market": market, "market_id": str(market_id),
            "specifier": specifier, "outcome": outcome, "odds": odds,
            "raw_prob": raw_prob, "combined_score": 60.0,
            "confidence": 92.0,
            "value_edge": edge, "raw_edge": edge,
            "implied_prob": 100.0 / odds,
            "score_breakdown": {"edge": 50.0 + edge, "confidence": 92,
                                "data": 70, "lowvar": 85, "news": 70,
                                "total": 60.0}}


def mk(i, edge=5.0, odds=1.50, action="KEEP", trigger="NONE",
       audit="SUPPORTED", league="Synthetic League", level="Senior",
       early=False, market="Over/Under", outcome="Over 2.5",
       market_family="totals", families=None, xg=None):
    v = {
        "eventId": "sr:match:920000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": league, "level": level,
        "kickoff_wat": "2026-12-12 12:00:00+01:00",
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "market_family": market_family, "market_id": "18",
        "specifier": "total=2.5", "odds": odds, "raw_prob": 70.0,
        "combined_score": 60.0, "confidence": 92, "c_hat": 92.0,
        "ev_value": round(92.0 * odds - 100.0, 1), "lb_ev": 0.05, # ev_value stamp: clean gate needs point EV > 0 (16 Dec soften)
        "implied_prob": 100.0 / odds, "value_edge": edge,
        "score_breakdown": {"edge": 50.0 + edge, "confidence": 92,
                            "data": 70, "lowvar": 85, "news": 70,
                            "total": 60.0},
        "thin_data": False, "early_pass_done": early, "pivoted": False,
        "bookAs": {"market_id": "18", "market_name": market,
                   "specifier": "total=2.5", "selection_desc": outcome},
        "goal_verifier": {
            "action": action, "trigger": trigger,
            "agreement": {"agree": True, "distance_pts": 1.0,
                          "evidence": "synthetic", "story_pick": None},
            "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                               "evidence": "synthetic", "flags": [],
                               "recomputed_prob": 70.0},
            "reason": "%s: synthetic" % trigger, "swap": None,
            "swap_target_audit": None},
        "evaluated_families": families or {},
    }
    if action in ("KEEP_LABELLED",):
        v["verifier_label"] = "VERIFIER_FLAG"
    if xg is not None:
        v["xg"] = xg
    return v


def cfg():
    return slip_builder.load_config(CONFIG)


def build(vs):
    with mock.patch.object(slip_builder, "_phase4_enabled",
                           return_value=True), \
            mock.patch.object(slip_builder, "_early_overnight_legs",
                              return_value=None):
        return slip_builder.build_slips(copy.deepcopy(vs), None, cfg())


def family_board(n=14):
    vs = []
    for i in range(n):
        fams = {
            "corners": {"best_line": line(
                "Corners - Over/Under", "900100", "Over 8.5",
                odds=1.60, edge=9.5 - i * 0.1, specifier="total=8.5")},
            "1x2": {"best_line": line("1X2", "1", "Home", odds=1.80,
                                      edge=9.0 - i * 0.1)},
            "draw_no_bet": {"best_line": line(
                "Draw No Bet", "11", "Home", odds=1.40, edge=2.0)},
            "double_chance": {"best_line": line(
                "Double Chance", "10", "Home or Draw", odds=1.30,
                edge=1.0)},
            # raw_prob coherent with the claimed edge: family
            # candidates rank on the post-normalise (shrunk) edge
            # since 14 Dec 2026, so an incoherent raw 70.0 at
            # implied 69.0 would shrink below the both_halves line.
            "halves": {"best_line": line(
                "2nd Half - Double Chance", "85", "Home or Draw",
                odds=1.80, edge=8.5 - i * 0.1, raw_prob=97.0)},
            "both_halves": {"best_line": line(
                "Both Halves Under X.5", "59", "No", odds=1.55,
                edge=3.0, specifier="total=1.5")},
        }
        vs.append(mk(i, edge=10.0 - i * 0.1, odds=1.50, families=fams))
    return vs


class TestEligibilityPhase5(unittest.TestCase):
    def elig(self, v):
        with mock.patch.object(slip_builder, "_phase4_enabled",
                               return_value=True):
            return slip_builder.eligibility(v, cfg())

    def test_model_labelled_leg_eligible(self):
        v = mk(1, action="KEEP_LABELLED", trigger="GOAL_STORY")
        self.assertEqual(self.elig(v), (True, "eligible"))

    def test_goal_both_and_weak_audit_eligible(self):
        for audit in ("WEAKLY_SUPPORTED", "UNVERIFIABLE"):
            v = mk(2, action="KEEP_LABELLED", trigger="GOAL_BOTH",
                   audit=audit)
            self.assertTrue(self.elig(v)[0], audit)
            v = mk(3, audit=audit)
            self.assertTrue(self.elig(v)[0], audit)

    def test_selfcheck_contradicted_without_hard_trigger_eligible(self):
        v = mk(4)
        v["engine_selfcheck"] = {"outcome": "CONTRADICTED",
                                 "m1_trigger": None}
        self.assertTrue(self.elig(v)[0])

    def test_hard_leg_labelled_eligible(self):
        # C-plus (F-350/F-351): M1 is a ranking-penalty label, never
        # exclusion; the leg stays slip-eligible.
        v = mk(5, action="KEEP_LABELLED", trigger="M1")
        ok, reason = self.elig(v)
        self.assertTrue(ok, reason)

    def test_not_supported_and_missing_verifier_labelled_eligible(self):
        # C-plus: weak/absent evidence audit and a missing verifier
        # block are labels, never exclusion.
        self.assertTrue(self.elig(mk(6, audit="NOT_SUPPORTED"))[0])
        v = mk(7)
        del v["goal_verifier"]
        self.assertTrue(self.elig(v)[0])

    def test_negative_value_labelled_cut_and_under_excluded(self):
        # C-plus: negative value never fences; only the product
        # definitions remain (cut family, Under direction).
        self.assertTrue(self.elig(mk(8, edge=-6.0))[0])
        self.assertFalse(self.elig(mk(
            9, market_family="cards_shots_fouls_offsides"))[0])
        self.assertFalse(self.elig(mk(10, outcome="Under 2.5"))[0])


class TestFamilyPools(unittest.TestCase):
    # Family-pool mechanism incl. corners_10: corners legs only
    # exist while the corners flag is ON (14 Dec 2026 flag-OFF
    # exclusion), so these mechanism tests enable it explicitly.
    def setUp(self):
        self._corners_env = mock.patch.dict(
            os.environ, {"GOAT_BATCHC_CORNERS_NB": "1",
             "GOAT_CORNERS_PROOF_FILE": os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "corners_proof_passing.json")})
        self._corners_env.start()
        self.addCleanup(self._corners_env.stop)

    def test_family_categories_fill_from_best_lines(self):
        out = build(family_board())
        for name, market in (("corners_10", "Corners - Over/Under"),
                             ("match_result_10", "1X2"),
                             ("halves_10", "2nd Half - Double Chance")):
            legs = out[name]["legs"]
            self.assertEqual(len(legs), 10, name)
            self.assertTrue(all(l["market"] == market for l in legs), name)
            self.assertEqual(len({l["eventId"] for l in legs}), 10, name)
            for l in legs:
                self.assertEqual(l["bookAs"]["market_id"], l["market_id"])
                self.assertEqual(l["bookAs"]["market_name"], l["market"])
                self.assertEqual(l["bookAs"]["specifier"], l["specifier"])
                self.assertEqual(l["bookAs"]["selection_desc"], l["outcome"])
                self.assertTrue(l["sourced_from"].startswith(
                    "family_best_line:"), l)

    def test_no_under_candidate_and_hard_fixture_labelled_in(self):
        vs = family_board(12)
        vs[0]["evaluated_families"]["corners"]["best_line"] = line(
            "Corners - Over/Under", "900100", "Under 8.5", edge=99.0,
            specifier="total=8.5")
        vs[1] = mk(1, action="KEEP_LABELLED", trigger="M1",
                   families=vs[1]["evaluated_families"])
        out = build(vs)
        ids = [l["eventId"] for l in out["corners_10"]["legs"]]
        # Under best line never enters (product definition); the
        # M1-labelled fixture's corners line does (C-plus label).
        self.assertNotIn(vs[0]["eventId"], ids)
        self.assertIn(vs[1]["eventId"], ids)
        self.assertTrue(all(not l["outcome"].startswith("Under")
                            for l in out["corners_10"]["legs"]))

    def test_final_selection_leg_is_candidate_and_deduped(self):
        vs = family_board(11)
        # Fixture 10's final pick is itself a corners leg with the
        # highest edge; it must appear once, as the final selection.
        # Doctrine EV ranking: the leg must also carry the best
        # lower-bound EV (confidence 75 @1.50), not edge alone.
        vs[10].update(market="Corners - Over/Under", outcome="Over 9.5",
                      market_family="corners", market_id="900100",
                      specifier="total=9.5", value_edge=50.0,
                      confidence=75.0, raw_prob=75.0)
        vs[10]["bookAs"] = {"market_id": "900100",
                            "market_name": "Corners - Over/Under",
                            "specifier": "total=9.5",
                            "selection_desc": "Over 9.5"}
        out = build(vs)
        legs = out["corners_10"]["legs"]
        self.assertEqual(legs[0]["eventId"], vs[10]["eventId"])
        self.assertEqual(legs[0]["outcome"], "Over 9.5")
        self.assertEqual(
            [l["eventId"] for l in legs].count(vs[10]["eventId"]), 1)


class TestTwentyThousand(unittest.TestCase):
    def test_reaches_target_distinct_from_lottery(self):
        vs = [mk(i, edge=30.0 - i * 0.1, odds=1.60) for i in range(45)]
        out = build(vs)
        legs = out["twenty_thousand_odds"]["legs"]
        # Band [20000,30000): 1.60^21=19342.81, the next leg
        # would reach 30948 >= ceiling, and every remaining leg is
        # also 1.60, so no band fit exists — ship closest below
        # the floor with the band reason, never over the ceiling.
        self.assertLess(out["twenty_thousand_odds"]["combined_odds"],
                        30000.0)
        self.assertAlmostEqual(out["twenty_thousand_odds"]
                               ["combined_odds"], 19342.81, places=1)
        self.assertIn("band ceiling",
                      out["twenty_thousand_odds"]["shortfall"])
        self.assertLessEqual(len(legs), 40)
        self.assertNotEqual(
            {l["eventId"] for l in legs},
            {l["eventId"] for l in out["lottery_ticket"]["legs"]})

    def test_identical_to_lottery_is_swapped_distinct(self):
        # 41 legs: edge order = index order. Lottery takes 0..39.
        # 20k accumulate in edge order reaches target only at leg 40,
        # i.e. the identical set; leg 41 must be swapped in.
        vs = []
        for i in range(41):
            odds = 1.30 if i < 40 else 1.60
            v = mk(i, edge=50.0 - i, odds=odds)
            # Doctrine EV ranking: confidence falls with index so
            # lower-bound-EV order = edge order = index order.
            v["confidence"] = 90.0 - i * 0.5 if i < 40 else 55.0
            v["c_hat"] = v["confidence"]
            # Stamped lb_ev stays positive and falls with index:
            # twenty_thousand_odds is a clean slip (15 Dec 2026),
            # so a negative leg would be excluded before the
            # distinctness swap this test proves.
            v["lb_ev"] = 0.40 - i * 0.005
            v["raw_prob"] = v["confidence"]
            vs.append(v)
        # tune odds so target is first reached at leg 40
        for v in vs[:40]:
            v["odds"] = 1.285
        self.assertLess(1.285 ** 39, 20000)
        self.assertGreaterEqual(1.285 ** 40, 20000)
        out = build(vs)
        legs = out["twenty_thousand_odds"]["legs"]
        self.assertTrue(legs)
        self.assertNotEqual(
            {l["eventId"] for l in legs},
            {l["eventId"] for l in out["lottery_ticket"]["legs"]})
        self.assertIn(vs[40]["eventId"], [l["eventId"] for l in legs])
        self.assertTrue(any("identical" in n.lower()
                            for n in out["twenty_thousand_odds"]["notes"]))


class TestNonSeniorAndEmptyReasons(unittest.TestCase):
    def test_nonsenior_fills_and_senior_slips_exclude_it(self):
        vs = family_board(12)
        vs.append(mk(30, edge=40.0, league="Liga MX, Women",
                     level="Women's", action="KEEP_LABELLED",
                     trigger="GOAL_STORY",
                     families=family_board(1)[0]["evaluated_families"]))
        vs.append(mk(31, edge=39.0, league="Premier League U21",
                     level="U21", action="KEEP_LABELLED",
                     trigger="GOAL_STORY"))
        out = build(vs)
        ns = [l["eventId"] for l in out["nonsenior"]["legs"]]
        self.assertEqual(set(ns), {vs[12]["eventId"], vs[13]["eventId"]})
        for name in ("defensible_10", "corners_10", "match_result_10",
                     "lottery_ticket"):
            self.assertNotIn(vs[12]["eventId"],
                             [l["eventId"] for l in out[name]["legs"]],
                             name)

    def test_every_category_has_legs_or_empty_reason(self):
        vs = family_board(12)
        for v in vs:
            v["xg"] = {"home": None, "away": None, "source": "footystats"}
        out = build(vs)
        self.assertEqual(len(out), 14)  # +Goal Rush Peter 13 Dec
        for name, info in out.items():
            self.assertIn("empty_reason", info, name)
            self.assertIn("pool_counts", info, name)
            if not info["legs"]:
                self.assertTrue(info["empty_reason"], name)
        self.assertIn("0/12 fixtures with xG values",
                      out["xg_10"]["empty_reason"])
        self.assertIn("early", out["overnight"]["empty_reason"].lower())

    def test_slips_document_carries_empty_reason(self):
        out = build(family_board(12))
        doc = slip_builder.slips_document(out)
        xg = [s for s in doc["slips"] if s["category"] == "xg_10"][0]
        self.assertEqual(xg["legs"], [])
        self.assertTrue(xg["empty_reason"])


class TestTelegramEmptyReason(unittest.TestCase):
    def test_real_reason_rendered_not_generic(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "codes.json"), "w") as f:
                json.dump({"codes": {}}, f)
            with open(os.path.join(d, "slips.json"), "w") as f:
                json.dump({"slips": [{
                    "name": "xG 10", "category": "xg_10", "legs": [],
                    "combined_odds": None, "hit_rate": None,
                    "empty_reason": "0/172 fixtures with xG values"}]}, f)
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump({"verdicts": []}, f)
            text = telegram.build(d, "2026-12-11")
        self.assertIn("xG 10 — 0/172 fixtures with xG values", text)


if __name__ == "__main__":
    unittest.main()
